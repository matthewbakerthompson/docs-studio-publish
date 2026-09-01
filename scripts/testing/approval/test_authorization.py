"""Tests for approver authorization and segregation of duties.

This is the first control an auditor tests, so these tests are written to be read
as the control's specification rather than as coverage. Three properties are being
locked down:

1. **The approver is not the author.** Enforced in code, always, with no caller
   parameter that turns it off.
2. **The approver is authorized.** Enforced whenever the verifier supplies the
   member list; an unresolvable group rejects rather than passes.
3. **Everything fails closed.** A missing field, an ambiguous identity, or an
   authorization that could not be resolved all reject.

Approval evidence in these tests is frequently built and then *mutated*, because
that is the real threat model: the evidence file is written by Power Automate, not
by any Python in this repository, so anything that can write the file can write
whatever it likes into it.

Where an identity comparison is genuinely undecidable, the test asserts the
undecidable outcome and says so in a comment. Those assertions are the honest
record of what this control does not cover.
"""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from docs_studio_publish.approval import (
    APPROVAL_STATUS_APPROVED,
    APPROVAL_STATUS_REJECTED,
    AUTHORITY_AZURE_DEVOPS_ENVIRONMENT,
    GATE_APPROVED,
    GATE_APPROVED_BREAK_GLASS,
    GATE_APPROVER_MISSING,
    GATE_APPROVER_NOT_AUTHORIZED,
    GATE_BREAK_GLASS_AUTHORIZER_NOT_INDEPENDENT,
    GATE_BREAK_GLASS_EXPIRED,
    GATE_BREAK_GLASS_INCOMPLETE,
    GATE_BREAK_GLASS_NOT_PERMITTED,
    GATE_GROUP_MISMATCH,
    GATE_GROUP_UNDECLARED,
    GATE_GROUP_UNRESOLVED,
    GATE_IDENTITY_UNRESOLVED,
    GATE_REQUESTED_BY_MISSING,
    GATE_SELF_APPROVAL,
    REASON_CONTENT_CHANGED,
    GroupAuthorization,
    build_approval_decision,
    build_approval_request,
    check_approval_gate,
    validate_approval_evidence,
    write_approval_evidence,
)
from docs_studio_publish.approval_cli import main as approval_cli_main
from docs_studio_publish.errors import (
    ApprovalAuthorizationError,
    SeparationOfDutiesError,
)
from docs_studio_publish.identity import (
    BASIS_DISPLAY_NAME,
    BASIS_UPN,
    BASIS_UPN_DISPLAY_HEURISTIC,
    MATCH_DIFFERENT,
    MATCH_SAME,
    MATCH_UNRESOLVED,
    compare_identities,
    normalize_group_name,
    normalize_identity,
    resolve_membership,
)

COMMIT = "abc123"
BUNDLE = "b" * 64
FINGERPRINT = "d" * 64
GROUP = "Enterprise Architecture Leadership"

AUTHOR = "dev.user@cardworks.com"
APPROVER = "lead.architect@cardworks.com"
INDEPENDENT = "ciso.office@cardworks.com"


def future(days: int = 1) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat().replace("+00:00", "Z")


def past(days: int = 1) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat().replace("+00:00", "Z")


def break_glass_block(
    *,
    invoked=True,
    justification="The sole named approver authored this change during a regulatory filing freeze.",
    ticket="GOV-4821",
    authorized_by=INDEPENDENT,
    expires_at=None,
):
    return {
        "invoked": invoked,
        "justification": justification,
        "ticket": ticket,
        "authorized_by": authorized_by,
        "expires_at": future() if expires_at is None else expires_at,
    }


def approved_evidence(
    *,
    requested_by=AUTHOR,
    approver=APPROVER,
    approver_group=GROUP,
    combined=FINGERPRINT,
    break_glass=None,
    bundle=BUNDLE,
):
    """Approved evidence, with `approver` written in after construction.

    `build_approval_decision` refuses to construct a self-approval, so the field is
    assigned afterwards. That is not a workaround for the test's convenience: it is
    the shape of the attack, in which evidence arrives as JSON that never went
    through any constructor in this repository.
    """
    request = build_approval_request(
        organization="https://dev.azure.com/example",
        project="Architecture",
        repository_id="repo-id",
        pull_request_id=99,
        pull_request_url="https://dev.azure.com/example/_git/repo/pullrequest/99",
        source_branch="refs/heads/feature/standards-update",
        commit_sha=COMMIT,
        bundle_hash_sha256=bundle,
        approval_reasons=[REASON_CONTENT_CHANGED],
        publication_fingerprint={"combined_sha256": combined},
        requested_by="placeholder.author",
        approver_group=approver_group,
        break_glass=break_glass,
    )
    decision = build_approval_decision(
        request,
        status=APPROVAL_STATUS_APPROVED,
        approver="placeholder.approver",
        approval_id="teams-approval-1",
    )
    decision["requested_by"] = requested_by
    decision["approver"] = approver
    return decision


def gate(evidence, **kwargs):
    kwargs.setdefault("commit_sha", COMMIT)
    kwargs.setdefault("bundle_hash_sha256", BUNDLE)
    return validate_approval_evidence(evidence, **kwargs)


class SelfApprovalTest(unittest.TestCase):
    def test_author_approving_own_change_is_rejected(self):
        result = gate(approved_evidence(requested_by=AUTHOR, approver=AUTHOR))
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_SELF_APPROVAL)
        self.assertEqual(result.checks["separation_of_duties"]["basis"], BASIS_UPN)

    def test_casing_difference_is_the_same_person(self):
        """`Matt.Thompson@` and `matt.thompson@` are one Entra principal."""
        result = gate(
            approved_evidence(
                requested_by="Matt.Thompson@cardworks.com",
                approver="matt.thompson@CARDWORKS.COM",
            )
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_SELF_APPROVAL)

    def test_a_different_person_still_passes(self):
        result = gate(approved_evidence())
        self.assertTrue(result.ok)
        self.assertEqual(result.reason, GATE_APPROVED)
        self.assertTrue(result.checks["separation_of_duties"]["enforced"])

    def test_there_is_no_parameter_that_skips_the_duties_check(self):
        """The control has no off switch, so nobody has to prove it was not used."""
        import inspect

        for function in (validate_approval_evidence, check_approval_gate):
            parameters = set(inspect.signature(function).parameters)
            with self.subTest(function=function.__name__):
                self.assertNotIn("enforce_separation_of_duties", parameters)
                self.assertNotIn("skip_separation_of_duties", parameters)

    def test_check_approval_gate_inherits_the_check_from_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.json"
            write_approval_evidence(
                approved_evidence(requested_by=AUTHOR, approver=AUTHOR), path
            )
            result = check_approval_gate(
                path, commit_sha=COMMIT, bundle_hash_sha256=BUNDLE
            )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_SELF_APPROVAL)


class IdentityFormTest(unittest.TestCase):
    """What different identity forms for one person can and cannot resolve to.

    Each case states the verdict the gate reaches. The `unresolved` cases are the
    documented limits of the control: they reject, so the limit costs availability
    rather than integrity, but they are not detections of self-approval.
    """

    def test_forms_this_can_prove_are_the_same_person(self):
        detectable = [
            # (requested_by, approver, why)
            ("matt.thompson@cardworks.com", "MATT.THOMPSON@Cardworks.com", "case only"),
            ("matt.thompson@cardworks.com", "Matt Thompson", "UPN prefix tokenizes to the display name"),
            ("matt.thompson@cardworks.com", "Thompson, Matt", "Last, First is reordered"),
            ("matt.thompson@cardworks.com", "mailto:matt.thompson@cardworks.com", "scheme prefix"),
            (
                "matt.thompson@cardworks.com",
                "Matt Thompson <matt.thompson@cardworks.com>",
                "display name wrapping an address",
            ),
            ("CARDWORKS\\matt.thompson", "matt.thompson@cardworks.com", "down-level prefix equals UPN prefix"),
            ("Matt Thompson", "matt thompson", "display name casing"),
            ("dev.user", "Dev User", "separator versus space in a name-like token"),
            (
                "9f1c2a44-5b6d-4e7f-8a90-1b2c3d4e5f60",
                "{9F1C2A44-5B6D-4E7F-8A90-1B2C3D4E5F60}",
                "object ID braces and casing",
            ),
        ]
        for requested_by, approver, why in detectable:
            with self.subTest(why=why):
                result = gate(approved_evidence(requested_by=requested_by, approver=approver))
                self.assertFalse(result.ok)
                self.assertEqual(result.reason, GATE_SELF_APPROVAL)

    def test_forms_this_cannot_decide_and_therefore_rejects(self):
        """Undecidable is not a pass. These reject with a reason naming the ambiguity."""
        undecidable = [
            (
                "Matt Thompson",
                "mthompson@cardworks.com",
                "a display name against a UPN prefix that is not derived from it",
            ),
            (
                "9f1c2a44-5b6d-4e7f-8a90-1b2c3d4e5f60",
                "matt.thompson@cardworks.com",
                "an object ID against an address; opaque without a directory",
            ),
            (
                "CARDWORKS\\mt1",
                "matt.thompson@cardworks.com",
                "sAMAccountName and UPN prefix are independently assignable",
            ),
        ]
        for requested_by, approver, why in undecidable:
            with self.subTest(why=why):
                result = gate(approved_evidence(requested_by=requested_by, approver=approver))
                self.assertFalse(result.ok)
                self.assertEqual(result.reason, GATE_IDENTITY_UNRESOLVED)

    def test_the_hole_two_accounts_for_one_human_is_not_detected(self):
        """The largest residual gap, asserted rather than left implicit.

        A human with two directory accounts can author under one and approve under
        the other, and this passes. Nothing computable from the two strings joins
        them; only a directory lookup that maps both to a single object ID would.
        The mitigation is at the pipeline layer: emit one identity form from one
        authoritative source for both fields.
        """
        result = gate(
            approved_evidence(
                requested_by="matt.thompson@cardworks.com",
                approver="mthompson@cardworks.onmicrosoft.com",
            )
        )
        self.assertTrue(result.ok, "documented limitation: cross-tenant alias is not detected")

    def test_diacritic_variants_are_treated_as_different_names(self):
        """Also a documented limit: folding accents would merge distinct names."""
        result = gate(approved_evidence(requested_by="Jose Garcia", approver="José García"))
        self.assertTrue(result.ok, "documented limitation: accent variants read as two names")

    def test_plus_addressing_is_not_stripped(self):
        """Entra UPNs do not subaddress, so stripping a tag would merge real UPNs."""
        match = compare_identities("a+ea@cardworks.com", "a@cardworks.com")
        self.assertEqual(match.verdict, MATCH_DIFFERENT)


class MissingIdentityTest(unittest.TestCase):
    def test_missing_requested_by_is_rejected(self):
        evidence = approved_evidence()
        evidence["requested_by"] = ""
        result = gate(evidence)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_REQUESTED_BY_MISSING)

    def test_absent_requested_by_key_is_rejected(self):
        evidence = approved_evidence()
        del evidence["requested_by"]
        result = gate(evidence)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_REQUESTED_BY_MISSING)

    def test_missing_approver_is_rejected(self):
        evidence = approved_evidence()
        evidence["approver"] = "   "
        result = gate(evidence)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_APPROVER_MISSING)

    def test_null_identities_are_rejected_not_coerced(self):
        evidence = approved_evidence()
        evidence["approver"] = None
        result = gate(evidence)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_APPROVER_MISSING)


class GroupAuthorizationTest(unittest.TestCase):
    def authorization(self, *members, group=GROUP, resolved_by=AUTHORITY_AZURE_DEVOPS_ENVIRONMENT):
        return GroupAuthorization.from_members(
            group=group, members=members, resolved_by=resolved_by
        )

    def test_authorized_member_passes(self):
        result = gate(approved_evidence(), authorization=self.authorization(APPROVER, INDEPENDENT))
        self.assertTrue(result.ok)
        self.assertEqual(result.reason, GATE_APPROVED)
        self.assertTrue(result.checks["approver_group"]["authorized"])
        self.assertEqual(
            result.checks["approver_group"]["resolved_by"], AUTHORITY_AZURE_DEVOPS_ENVIRONMENT
        )

    def test_approver_outside_the_group_is_rejected(self):
        result = gate(
            approved_evidence(approver="random.dev@cardworks.com"),
            authorization=self.authorization(APPROVER, INDEPENDENT),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_APPROVER_NOT_AUTHORIZED)

    def test_unresolvable_group_rejects_rather_than_passing(self):
        """A resolver that returned nothing must not read as 'nothing to check'."""
        result = gate(approved_evidence(), authorization=self.authorization())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_GROUP_UNRESOLVED)

    def test_evidence_naming_a_different_group_is_rejected(self):
        result = gate(
            approved_evidence(approver_group="Platform Engineering"),
            authorization=self.authorization(APPROVER),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_GROUP_MISMATCH)

    def test_evidence_naming_no_group_is_rejected(self):
        result = gate(
            approved_evidence(approver_group=""), authorization=self.authorization(APPROVER)
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_GROUP_UNDECLARED)

    def test_group_name_comparison_ignores_case_and_spacing(self):
        result = gate(
            approved_evidence(approver_group="  enterprise   architecture LEADERSHIP "),
            authorization=self.authorization(APPROVER),
        )
        self.assertTrue(result.ok)

    def test_a_heuristic_identity_match_does_not_authorize(self):
        """Membership needs a strong basis; over-matching here would grant access.

        The asymmetry is deliberate. The same heuristic that is good enough to
        *refuse* an approval is not good enough to *grant* one, because the two
        errors point in opposite directions.
        """
        result = gate(
            approved_evidence(),
            authorization=self.authorization("Lead Architect"),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_APPROVER_NOT_AUTHORIZED)
        self.assertEqual(
            result.checks["approver_group"]["weak_candidates"], ["Lead Architect"]
        )

    def test_membership_matches_on_object_id(self):
        object_id = "9f1c2a44-5b6d-4e7f-8a90-1b2c3d4e5f60"
        result = gate(
            approved_evidence(approver=object_id, requested_by=AUTHOR),
            authorization=self.authorization(object_id.upper()),
        )
        # The approver is an object ID and the author is a UPN, so the duties
        # comparison is undecidable and rejects before membership is consulted.
        # Recorded here so the interaction is not mistaken for an authorization bug.
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_IDENTITY_UNRESOLVED)
        self.assertTrue(resolve_membership(object_id, [object_id.upper()]).authorized)

    def test_omitting_authorization_says_so_instead_of_implying_a_check(self):
        result = gate(approved_evidence())
        self.assertTrue(result.ok)
        self.assertEqual(result.checks["approver_group"], "not_verified_in_code")
        self.assertIn("not_verified_in_code", json.dumps(result.to_dict()))

    def test_a_blank_group_is_a_configuration_error_not_a_lenient_default(self):
        with self.assertRaises(ApprovalAuthorizationError) as caught:
            GroupAuthorization.from_members(group="   ", members=[APPROVER])
        self.assertEqual(caught.exception.code, "approval_authorization_error")

    def test_an_unattributed_member_list_is_a_configuration_error(self):
        with self.assertRaises(ApprovalAuthorizationError):
            GroupAuthorization.from_members(group=GROUP, members=[APPROVER], resolved_by="")


class BreakGlassTest(unittest.TestCase):
    def self_approved(self, **block_overrides):
        return approved_evidence(
            requested_by=AUTHOR,
            approver=AUTHOR,
            break_glass=break_glass_block(**block_overrides),
        )

    def test_a_complete_waiver_permits_a_self_approval_and_is_named_in_the_reason(self):
        result = gate(self.self_approved(), allow_break_glass=True)
        self.assertTrue(result.ok)
        self.assertEqual(result.reason, GATE_APPROVED_BREAK_GLASS)
        self.assertEqual(result.checks["break_glass"]["ticket"], "GOV-4821")
        self.assertTrue(result.checks["separation_of_duties"]["waived_by_break_glass"])

    def test_the_verifier_must_opt_in_so_evidence_alone_cannot_waive(self):
        """Key one of two. A perfect block against a caller that did not opt in fails."""
        result = gate(self.self_approved())
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_NOT_PERMITTED)

    def test_the_evidence_must_opt_in_so_the_flag_alone_cannot_waive(self):
        """Key two of two. `--allow-break-glass` on its own waives nothing."""
        result = gate(
            approved_evidence(requested_by=AUTHOR, approver=AUTHOR), allow_break_glass=True
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_SELF_APPROVAL)

    def test_omission_cannot_invoke_a_waiver(self):
        for block, why in (
            (None, "no break_glass block at all"),
            ({}, "an empty block"),
            ({"invoked": False}, "an explicit false"),
            ({"invoked": "true"}, "the string true rather than the boolean"),
            ({"invoked": 1}, "a truthy non-boolean"),
        ):
            with self.subTest(why=why):
                evidence = approved_evidence(requested_by=AUTHOR, approver=AUTHOR)
                if block is None:
                    evidence.pop("break_glass", None)
                else:
                    evidence["break_glass"] = block
                result = gate(evidence, allow_break_glass=True)
                self.assertFalse(result.ok)
                self.assertEqual(result.reason, GATE_SELF_APPROVAL)

    def test_a_waiver_must_explain_itself(self):
        result = gate(self.self_approved(justification="needed"), allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_INCOMPLETE)

    def test_a_waiver_must_cite_a_ticket(self):
        result = gate(self.self_approved(ticket=""), allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_INCOMPLETE)

    def test_a_waiver_cannot_be_authorized_by_the_approver(self):
        result = gate(self.self_approved(authorized_by=AUTHOR), allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_AUTHORIZER_NOT_INDEPENDENT)

    def test_a_waiver_authorizer_who_cannot_be_distinguished_is_refused(self):
        """Independence has to be provable, not merely unrefuted."""
        result = gate(
            self.self_approved(authorized_by="9f1c2a44-5b6d-4e7f-8a90-1b2c3d4e5f60"),
            allow_break_glass=True,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_AUTHORIZER_NOT_INDEPENDENT)

    def test_an_expired_waiver_is_refused(self):
        result = gate(self.self_approved(expires_at=past()), allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_EXPIRED)

    def test_a_waiver_without_a_time_zone_is_refused(self):
        result = gate(self.self_approved(expires_at="2099-01-01T00:00:00"), allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_INCOMPLETE)

    def test_expiry_is_evaluated_against_an_injectable_clock(self):
        evidence = self.self_approved(expires_at="2030-01-01T00:00:00Z")
        after = datetime(2030, 6, 1, tzinfo=timezone.utc)
        result = gate(evidence, allow_break_glass=True, now=after)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_EXPIRED)

    def test_a_broken_waiver_fails_the_gate_even_when_duties_would_pass(self):
        """A request for an exception is never silently discarded."""
        evidence = approved_evidence(break_glass=break_glass_block(ticket=""))
        result = gate(evidence, allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_BREAK_GLASS_INCOMPLETE)

    def test_an_unused_valid_waiver_is_recorded_but_does_not_change_the_verdict(self):
        evidence = approved_evidence(break_glass=break_glass_block())
        result = gate(evidence, allow_break_glass=True)
        self.assertTrue(result.ok)
        self.assertEqual(result.reason, GATE_APPROVED)
        self.assertTrue(result.checks["break_glass"]["declared_but_unused"])

    def test_a_waiver_does_not_waive_group_authorization(self):
        result = gate(
            self.self_approved(),
            allow_break_glass=True,
            authorization=GroupAuthorization.from_members(group=GROUP, members=[APPROVER]),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_APPROVER_NOT_AUTHORIZED)

    def test_a_waiver_does_not_waive_artifact_binding(self):
        result = gate(self.self_approved(), commit_sha="different", allow_break_glass=True)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "commit_sha_mismatch")

    def test_a_waiver_does_not_waive_an_unresolvable_identity(self):
        """The remedy for ambiguity is consistent identity forms, not an exception.

        Two rejections are available here and both are correct, so the test asserts
        which one fires and why. Ambiguous identity forms make the *waiver* itself
        unverifiable before they make the duties check unverifiable: independence
        from an unresolvable `requested_by` cannot be proved either, and no
        authorizer exists that could be proved independent of both a display name
        and an unrelated UPN. So an invoked waiver over mixed forms is refused for
        failing its own independence requirement, and a declined one is refused for
        the ambiguity. There is no ordering of these two in which the gate passes.
        """
        mixed = dict(requested_by="Matt Thompson", approver="mthompson@cardworks.com")

        invoked = gate(
            approved_evidence(**mixed, break_glass=break_glass_block()),
            allow_break_glass=True,
        )
        self.assertFalse(invoked.ok)
        self.assertEqual(invoked.reason, GATE_BREAK_GLASS_AUTHORIZER_NOT_INDEPENDENT)

        declined = gate(approved_evidence(**mixed), allow_break_glass=True)
        self.assertFalse(declined.ok)
        self.assertEqual(declined.reason, GATE_IDENTITY_UNRESOLVED)

    def test_build_approval_request_always_emits_an_explicit_declined_block(self):
        request = build_approval_request(
            organization="https://dev.azure.com/example",
            project="Architecture",
            repository_id="repo-id",
            pull_request_id=1,
            pull_request_url="https://dev.azure.com/example/_git/repo/pullrequest/1",
            source_branch="refs/heads/feature/x",
            commit_sha=COMMIT,
            bundle_hash_sha256=BUNDLE,
            approval_reasons=[REASON_CONTENT_CHANGED],
        )
        self.assertIs(request["break_glass"]["invoked"], False)

    def test_a_string_invoked_is_coerced_to_false_at_request_time(self):
        request = build_approval_request(
            organization="https://dev.azure.com/example",
            project="Architecture",
            repository_id="repo-id",
            pull_request_id=1,
            pull_request_url="https://dev.azure.com/example/_git/repo/pullrequest/1",
            source_branch="refs/heads/feature/x",
            commit_sha=COMMIT,
            bundle_hash_sha256=BUNDLE,
            approval_reasons=[REASON_CONTENT_CHANGED],
            break_glass={"invoked": "true", "ticket": "GOV-1"},
        )
        self.assertIs(request["break_glass"]["invoked"], False)


class DecisionConstructionTest(unittest.TestCase):
    def request(self, *, requested_by):
        return build_approval_request(
            organization="https://dev.azure.com/example",
            project="Architecture",
            repository_id="repo-id",
            pull_request_id=5,
            pull_request_url="https://dev.azure.com/example/_git/repo/pullrequest/5",
            source_branch="refs/heads/feature/x",
            commit_sha=COMMIT,
            bundle_hash_sha256=BUNDLE,
            approval_reasons=[REASON_CONTENT_CHANGED],
            requested_by=requested_by,
        )

    def test_constructing_a_self_approval_raises(self):
        with self.assertRaises(SeparationOfDutiesError) as caught:
            build_approval_decision(
                self.request(requested_by="Matt Thompson"),
                status=APPROVAL_STATUS_APPROVED,
                approver="matt.thompson@cardworks.com",
                approval_id="teams-approval-1",
            )
        self.assertEqual(caught.exception.code, "approval_separation_of_duties_error")

    def test_the_author_may_still_reject_their_own_change(self):
        decision = build_approval_decision(
            self.request(requested_by=AUTHOR),
            status=APPROVAL_STATUS_REJECTED,
            approver=AUTHOR,
            approval_id="teams-approval-1",
        )
        self.assertEqual(decision["status"], APPROVAL_STATUS_REJECTED)

    def test_an_undecidable_pair_is_left_for_the_gate_to_refuse(self):
        """The builder is a guard, not the control; only the gate has to be complete."""
        decision = build_approval_decision(
            self.request(requested_by="Matt Thompson"),
            status=APPROVAL_STATUS_APPROVED,
            approver="mthompson@cardworks.com",
            approval_id="teams-approval-1",
        )
        result = gate(decision)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, GATE_IDENTITY_UNRESOLVED)


class ArtifactBindingNotRegressedTest(unittest.TestCase):
    """The checks that already existed must still hold, and still take priority."""

    def test_commit_binding_still_enforced(self):
        result = gate(approved_evidence(), commit_sha="different")
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "commit_sha_mismatch")

    def test_bundle_hash_binding_still_enforced(self):
        result = gate(approved_evidence(), bundle_hash_sha256="a" * 64)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "bundle_hash_mismatch")

    def test_fingerprint_binding_still_enforced(self):
        result = gate(approved_evidence(), publication_fingerprint_sha256="e" * 64)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "publication_fingerprint_mismatch")

    def test_fingerprint_binding_still_passes_when_it_matches(self):
        result = gate(approved_evidence(), publication_fingerprint_sha256=FINGERPRINT)
        self.assertTrue(result.ok)

    def test_missing_fingerprint_in_evidence_still_rejected(self):
        result = gate(
            approved_evidence(combined=""), publication_fingerprint_sha256=FINGERPRINT
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "publication_fingerprint_missing")

    def test_non_approved_status_still_rejected_before_anything_else(self):
        evidence = approved_evidence()
        evidence["status"] = APPROVAL_STATUS_REJECTED
        result = gate(evidence)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "approval_status_rejected")

    def test_missing_approval_id_still_rejected(self):
        evidence = approved_evidence()
        evidence["approval_id"] = ""
        result = gate(evidence)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "approval_metadata_missing")

    def test_artifact_binding_is_checked_before_identity(self):
        """A self-approval on the wrong commit reports the commit, as it always did."""
        result = gate(
            approved_evidence(requested_by=AUTHOR, approver=AUTHOR), commit_sha="different"
        )
        self.assertEqual(result.reason, "commit_sha_mismatch")


class IdentityUnitTest(unittest.TestCase):
    def test_forms_are_classified(self):
        cases = [
            ("matt.thompson@cardworks.com", "upn"),
            ("CARDWORKS\\matt.thompson", "down_level"),
            ("9f1c2a44-5b6d-4e7f-8a90-1b2c3d4e5f60", "object_id"),
            ("Matt Thompson", "display_name"),
            ("", "absent"),
            ("   ", "absent"),
        ]
        for value, form in cases:
            with self.subTest(value=value):
                self.assertEqual(normalize_identity(value).form, form)

    def test_non_strings_are_absent_rather_than_coerced(self):
        for value in (None, 42, [], {}):
            with self.subTest(value=value):
                self.assertFalse(normalize_identity(value).present)

    def test_absent_on_either_side_is_unresolved_not_different(self):
        self.assertEqual(compare_identities("", APPROVER).verdict, MATCH_UNRESOLVED)
        self.assertEqual(compare_identities(APPROVER, None).verdict, MATCH_UNRESOLVED)

    def test_match_basis_is_reported(self):
        self.assertEqual(compare_identities(APPROVER, APPROVER.upper()).basis, BASIS_UPN)
        self.assertEqual(
            compare_identities("lead.architect@cardworks.com", "Lead Architect").basis,
            BASIS_UPN_DISPLAY_HEURISTIC,
        )
        self.assertEqual(
            compare_identities("Lead Architect", "lead architect").basis, BASIS_DISPLAY_NAME
        )

    def test_same_form_mismatch_is_different(self):
        self.assertEqual(compare_identities(AUTHOR, APPROVER).verdict, MATCH_DIFFERENT)

    def test_group_names_normalize_on_case_and_whitespace_only(self):
        self.assertEqual(normalize_group_name("  EA   Leadership "), "ea leadership")
        self.assertNotEqual(normalize_group_name("EA Leadership"), normalize_group_name("EA-Leadership"))

    def test_membership_reports_the_matched_member(self):
        outcome = resolve_membership("LEAD.ARCHITECT@cardworks.com", [AUTHOR, APPROVER])
        self.assertTrue(outcome.authorized)
        self.assertEqual(outcome.matched_member, APPROVER)
        self.assertEqual(outcome.basis, BASIS_UPN)

    def test_membership_of_an_absent_identity_is_refused(self):
        self.assertFalse(resolve_membership("", [APPROVER]).authorized)

    def test_object_id_against_a_name_is_never_same(self):
        match = compare_identities("9f1c2a44-5b6d-4e7f-8a90-1b2c3d4e5f60", "Matt Thompson")
        self.assertEqual(match.verdict, MATCH_UNRESOLVED)
        self.assertNotEqual(match.verdict, MATCH_SAME)


class CheckGateCliTest(unittest.TestCase):
    def write(self, tmp, evidence):
        path = Path(tmp) / "evidence.json"
        write_approval_evidence(evidence, path)
        return path

    def run_cli(self, path, *extra):
        return approval_cli_main(
            [
                "check-gate",
                "--evidence",
                str(path),
                "--commit-sha",
                COMMIT,
                "--bundle-hash-sha256",
                BUNDLE,
                "--json",
                *extra,
            ]
        )

    def test_self_approval_fails_the_cli_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, approved_evidence(requested_by=AUTHOR, approver=AUTHOR))
            self.assertEqual(self.run_cli(path), 1)

    def test_group_authorization_passes_through_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, approved_evidence())
            code = self.run_cli(
                path,
                "--approver-group",
                GROUP,
                "--approver-group-member",
                APPROVER,
                "--approver-group-member",
                INDEPENDENT,
            )
            self.assertEqual(code, 0)

    def test_unauthorized_approver_fails_through_the_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, approved_evidence(approver="random.dev@cardworks.com"))
            code = self.run_cli(
                path, "--approver-group", GROUP, "--approver-group-member", APPROVER
            )
            self.assertEqual(code, 1)

    def test_named_group_with_no_members_fails_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, approved_evidence())
            self.assertEqual(self.run_cli(path, "--approver-group", GROUP), 1)

    def test_members_without_a_group_is_a_configuration_error(self):
        """Exit 2, not 0: the operator asked for authorization and misconfigured it."""
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, approved_evidence())
            self.assertEqual(self.run_cli(path, "--approver-group-member", APPROVER), 2)

    def test_break_glass_requires_the_cli_flag(self):
        evidence = approved_evidence(
            requested_by=AUTHOR, approver=AUTHOR, break_glass=break_glass_block()
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, evidence)
            self.assertEqual(self.run_cli(path), 1)
            self.assertEqual(self.run_cli(path, "--allow-break-glass"), 0)


if __name__ == "__main__":
    unittest.main()
