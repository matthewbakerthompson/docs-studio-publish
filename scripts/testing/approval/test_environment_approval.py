"""Tests for consuming an Azure DevOps Environment approval as governance evidence.

Two properties are being locked down and they pull in opposite directions.

The first is that the fingerprint binding survives the move to an Environment
check. An ADO approval says a human clicked approve on a run; it says nothing
about content. Every test below that touches promotion asks whether content the
approver never saw can reach production, and the answer has to be no.

The second is that nothing fails open. An approval record with no approver, a
stage with no approval check, a commit that no pull request produced -- each of
those is a case where the honest answer is "this cannot be verified", and the
tests assert a refusal rather than a pass.

The pipeline half of this cannot be executed here. What can be checked is that
the YAML parses, that the stages and their conditions resolve in the right order,
and that the names the recording step depends on -- the stage identifier, the
output variable, the artifact -- actually agree with what the pipeline declares.
Those are exactly the mistakes a rename introduces silently.
"""

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import yaml

from docs_studio_publish.ado_approval import (
    ATTESTATION_STATUS_NOT_REQUIRED,
    PROMOTION_APPROVED,
    PROMOTION_FINGERPRINT_MISMATCH,
    PROMOTION_NOT_REQUIRED,
    PROMOTION_PULL_REQUEST_MISMATCH,
    PROMOTION_SOURCE_COMMIT_MISMATCH,
    PROMOTION_SOURCE_COMMIT_MISSING,
    ApproverIdentity,
    EnvironmentApproval,
    EnvironmentApprovalError,
    build_environment_decision,
    build_not_required_attestation,
    evaluate_promotion,
    find_stage_approval_id,
    parse_environment_approval,
    github_pull_request_for_merge_commit,
    pull_request_for_merge_commit,
    resolve_pull_request,
    unwrap_approval_request,
)
from docs_studio_publish.ado_approval_cli import main as ado_main
from docs_studio_publish.approval import (
    AUTHORITY_AZURE_DEVOPS_ENVIRONMENT,
    GATE_SELF_APPROVAL,
    REASON_CONTENT_CHANGED,
    build_approval_request,
)
from docs_studio_publish.errors import SeparationOfDutiesError

REPO_ROOT = Path(__file__).resolve().parents[3]
PIPELINE_PATH = REPO_ROOT / "azure-pipelines/governance-approval.yml"
TEMPLATE_PATH = REPO_ROOT / "azure-pipelines/templates/require-variables.yml"

APPROVED_FINGERPRINT = "a" * 64
OTHER_FINGERPRINT = "b" * 64
BUNDLE_HASH = "c" * 64
# Mixed hex so the case-insensitive comparisons are actually exercised; a string
# of repeated digits would pass an upper()/lower() test without proving anything.
MERGE_COMMIT = "a1b2c3d4" * 5
PR_HEAD_COMMIT = "f0e1d2c3" * 5


def timeline(*, stage="GovernanceApproval", approvals=1, checkpoint=True):
    """A build timeline shaped like the one the Build Timeline API returns."""
    records = [
        {"id": "stage-1", "type": "Stage", "identifier": stage, "parentId": None},
        {"id": "stage-2", "type": "Stage", "identifier": "Validate", "parentId": None},
        {"id": "job-1", "type": "Job", "identifier": "Deploy", "parentId": "stage-1"},
    ]
    if checkpoint:
        records.append({"id": "check-1", "type": "Checkpoint", "parentId": "stage-1"})
        for index in range(approvals):
            records.append(
                {
                    "id": f"approval-{index + 1}",
                    "type": "Checkpoint.Approval",
                    "parentId": "check-1",
                }
            )
    return {"records": records}


def approvals_payload(
    *,
    approval_id="approval-1",
    status="approved",
    steps=None,
):
    if steps is None:
        steps = [
            {
                "status": "approved",
                "actualApprover": {
                    "displayName": "Lead Architect",
                    "uniqueName": "lead.architect@example.com",
                    "id": "3b3db741-9d03-4e32-a7c0-6c3dfc2013c1",
                },
                "comment": "Reviewed the standard text.",
                "lastModifiedOn": "2026-08-31T12:00:00Z",
            }
        ]
    return {
        "value": [
            {
                "id": approval_id,
                "status": status,
                "minRequiredApprovers": 1,
                "lastModifiedOn": "2026-08-31T12:00:00Z",
                "steps": steps,
            }
        ]
    }


def pending_request(*, requested_by="dev.user@example.com", combined=APPROVED_FINGERPRINT):
    request = build_approval_request(
        organization="https://dev.azure.com/example",
        project="Architecture",
        repository_id="repo-id",
        pull_request_id=42,
        pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
        source_branch="refs/heads/feature/standards-update",
        commit_sha=MERGE_COMMIT,
        bundle_hash_sha256=BUNDLE_HASH,
        approval_reasons=[REASON_CONTENT_CHANGED],
        publication_fingerprint={"combined_sha256": combined},
        requested_by=requested_by,
        approver_group="Enterprise Architecture Leadership",
    )
    return {"approval_required": True, "request": request, "evidence_path": ""}


def environment_approval(*, approver="lead.architect@example.com"):
    return EnvironmentApproval(
        approval_id="approval-1",
        status="approved",
        approvers=(ApproverIdentity(unique_name=approver, display_name="Lead Architect"),),
        decided_at="2026-08-31T12:00:00Z",
        comment="",
        minimum_required_approvers=1,
    )


def approved_evidence(**overrides):
    decision = build_environment_decision(
        pending_request(**{k: v for k, v in overrides.items() if k in {"requested_by", "combined"}}),
        approval=environment_approval(),
        environment="docs-studio-governance-approval",
        run_id="4711",
        source_commit_sha=PR_HEAD_COMMIT,
    )
    return decision


def confirmed_approval(
    *,
    approval_id="approval-1",
    run_id=4711,
    pull_request_id=42,
    requested_for="dev.user@example.com",
):
    """What the publishing build read back from Azure DevOps about that approval."""
    return {
        "source": "azure_devops_api",
        "pull_request_id": pull_request_id,
        "environment": "docs-studio-governance-approval",
        "stage": "GovernanceApproval",
        "run_id": run_id,
        "requested_for": requested_for,
        "approval": {**environment_approval().to_dict(), "approval_id": approval_id},
    }


class TimelineLookupTest(unittest.TestCase):
    """There is no predefined variable for the approval id; it has to be walked to."""

    def test_the_stage_approval_is_found_through_its_checkpoint(self):
        self.assertEqual(
            find_stage_approval_id(timeline(), stage_identifier="GovernanceApproval"),
            "approval-1",
        )

    def test_the_lookup_is_case_insensitive_on_the_stage_name(self):
        self.assertEqual(
            find_stage_approval_id(timeline(), stage_identifier="governanceapproval"),
            "approval-1",
        )

    def test_a_stage_with_no_approval_check_fails_closed(self):
        """No Checkpoint.Approval means nothing gated the run."""
        with self.assertRaises(EnvironmentApprovalError) as raised:
            find_stage_approval_id(
                timeline(checkpoint=False), stage_identifier="GovernanceApproval"
            )
        self.assertIn("without an approval check", str(raised.exception))

    def test_an_unknown_stage_names_the_stages_it_did_find(self):
        with self.assertRaises(EnvironmentApprovalError) as raised:
            find_stage_approval_id(timeline(), stage_identifier="Promote")
        self.assertIn("GovernanceApproval", raised.exception.details["stages"])

    def test_two_approvals_on_one_stage_are_ambiguous_rather_than_guessed(self):
        with self.assertRaises(EnvironmentApprovalError):
            find_stage_approval_id(
                timeline(approvals=2), stage_identifier="GovernanceApproval"
            )

    def test_an_approval_belonging_to_another_stage_is_not_borrowed(self):
        payload = timeline()
        payload["records"].append({"id": "check-2", "type": "Checkpoint", "parentId": "stage-2"})
        payload["records"].append(
            {"id": "approval-9", "type": "Checkpoint.Approval", "parentId": "check-2"}
        )
        self.assertEqual(
            find_stage_approval_id(payload, stage_identifier="GovernanceApproval"),
            "approval-1",
        )


class ApprovalParsingTest(unittest.TestCase):
    def test_the_actual_approver_is_read_off_the_approved_step(self):
        approval = parse_environment_approval(approvals_payload(), approval_id="approval-1")
        self.assertEqual(approval.approver.principal, "lead.architect@example.com")
        self.assertEqual(approval.comment, "Reviewed the standard text.")
        self.assertEqual(approval.decided_at, "2026-08-31T12:00:00Z")

    def test_a_single_object_response_is_accepted_as_well_as_a_list(self):
        listed = approvals_payload()
        approval = parse_environment_approval(listed["value"][0], approval_id="approval-1")
        self.assertEqual(approval.approval_id, "approval-1")

    def test_pending_approvers_who_did_not_act_are_ignored(self):
        """With "at least 1 approver", ADO returns a null actualApprover per non-actor."""
        payload = approvals_payload(
            steps=[
                {"status": "pending", "actualApprover": None},
                {
                    "status": "approved",
                    "actualApprover": {"uniqueName": "chief.architect@example.com"},
                    "lastModifiedOn": "2026-08-31T13:00:00Z",
                },
            ]
        )
        approval = parse_environment_approval(payload, approval_id="approval-1")
        self.assertEqual(len(approval.approvers), 1)
        self.assertEqual(approval.approver.principal, "chief.architect@example.com")

    def test_a_response_without_steps_is_refused_and_names_the_fix(self):
        """Without $expand=steps there is no approver, and so no duties check."""
        payload = approvals_payload()
        del payload["value"][0]["steps"]
        with self.assertRaises(EnvironmentApprovalError) as raised:
            parse_environment_approval(payload, approval_id="approval-1")
        self.assertIn("$expand=steps", str(raised.exception))

    def test_an_approval_naming_no_actual_approver_is_refused(self):
        payload = approvals_payload(
            steps=[{"status": "approved", "actualApprover": None}]
        )
        with self.assertRaises(EnvironmentApprovalError):
            parse_environment_approval(payload, approval_id="approval-1")

    def test_an_approval_that_is_not_approved_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError) as raised:
            parse_environment_approval(
                approvals_payload(status="rejected"), approval_id="approval-1"
            )
        self.assertEqual(raised.exception.details["status"], "rejected")

    def test_a_response_for_a_different_approval_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError):
            parse_environment_approval(approvals_payload(), approval_id="approval-7")

    def test_the_upn_is_preferred_over_the_object_id(self):
        """The author is recorded as a UPN, so the approver has to be comparable."""
        identity = ApproverIdentity(
            unique_name="lead@example.com",
            display_name="Lead",
            object_id="3b3db741-9d03-4e32-a7c0-6c3dfc2013c1",
        )
        self.assertEqual(identity.principal, "lead@example.com")

    def test_an_object_id_is_used_only_when_there_is_no_upn(self):
        identity = ApproverIdentity(
            display_name="Lead", object_id="3b3db741-9d03-4e32-a7c0-6c3dfc2013c1"
        )
        self.assertEqual(identity.principal, "3b3db741-9d03-4e32-a7c0-6c3dfc2013c1")


class DecisionBindingTest(unittest.TestCase):
    """The approval has to carry what it was granted for, or it binds nothing."""

    def test_the_publication_fingerprint_survives_the_amendment(self):
        decision = approved_evidence()
        self.assertEqual(
            decision["package"]["publication_fingerprint"]["combined_sha256"],
            APPROVED_FINGERPRINT,
        )
        self.assertEqual(decision["package"]["bundle_hash_sha256"], BUNDLE_HASH)

    def test_the_approver_and_the_authority_are_recorded(self):
        decision = approved_evidence()
        self.assertEqual(decision["approver"], "lead.architect@example.com")
        self.assertEqual(
            decision["azure_devops_approval"]["authority"],
            AUTHORITY_AZURE_DEVOPS_ENVIRONMENT,
        )
        self.assertEqual(
            decision["azure_devops_approval"]["environment"],
            "docs-studio-governance-approval",
        )
        self.assertEqual(decision["azure_devops_approval"]["approval_id"], "approval-1")

    def test_the_pull_request_head_commit_is_bound(self):
        decision = approved_evidence()
        self.assertEqual(decision["azure_devops"]["source_commit_sha"], PR_HEAD_COMMIT)

    def test_the_callback_block_is_removed_rather_than_blanked(self):
        """Nothing calls back. A retained token field would imply a live secret."""
        self.assertNotIn("callback", approved_evidence())

    def test_the_requester_is_preserved_for_the_duties_check(self):
        decision = approved_evidence()
        self.assertEqual(decision["requested_by"], "dev.user@example.com")

    def test_an_approver_who_is_the_author_is_refused_on_the_pull_request(self):
        """Azure DevOps attests the group; only code can see the author."""
        with self.assertRaises(SeparationOfDutiesError):
            build_environment_decision(
                pending_request(requested_by="lead.architect@example.com"),
                approval=environment_approval(),
                environment="docs-studio-governance-approval",
                source_commit_sha=PR_HEAD_COMMIT,
            )

    def test_a_payload_that_is_not_a_request_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError):
            unwrap_approval_request({"nothing": "useful"})

    def test_a_bare_request_is_accepted_as_well_as_the_wrapper(self):
        wrapped = pending_request()
        self.assertEqual(
            unwrap_approval_request(wrapped["request"])["requested_by"],
            "dev.user@example.com",
        )


class PullRequestResolutionTest(unittest.TestCase):
    """Resolving a commit on main back to the pull request that produced it."""

    def _payload(self, *, commit=MERGE_COMMIT, entries=None):
        if entries is None:
            entries = [
                {
                    "pullRequestId": 42,
                    "status": "completed",
                    "targetRefName": "refs/heads/main",
                    "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT},
                }
            ]
        return {"results": [{commit: entries}]}

    def test_a_merged_commit_resolves_to_its_pull_request_and_head(self):
        identifier, head = pull_request_for_merge_commit(
            self._payload(), merge_commit=MERGE_COMMIT, target_branch="main"
        )
        self.assertEqual(identifier, 42)
        self.assertEqual(head, PR_HEAD_COMMIT)

    def test_the_commit_key_is_matched_case_insensitively(self):
        identifier, _ = pull_request_for_merge_commit(
            self._payload(commit=MERGE_COMMIT.upper()),
            merge_commit=MERGE_COMMIT,
            target_branch="main",
        )
        self.assertEqual(identifier, 42)

    def test_a_direct_push_resolves_to_nothing_and_fails_closed(self):
        """The whole control against pushing governance content straight to main."""
        with self.assertRaises(EnvironmentApprovalError) as raised:
            pull_request_for_merge_commit({"results": [{}]}, merge_commit=MERGE_COMMIT, target_branch="main")
        self.assertIn("no completed pull request", str(raised.exception).lower())

    def test_two_pull_requests_claiming_one_commit_are_ambiguous(self):
        payload = self._payload(
            entries=[
                {"pullRequestId": 42, "targetRefName": "refs/heads/main", "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT}},
                {"pullRequestId": 43, "targetRefName": "refs/heads/main", "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT}},
            ]
        )
        with self.assertRaises(EnvironmentApprovalError):
            pull_request_for_merge_commit(payload, merge_commit=MERGE_COMMIT, target_branch="main")

    def test_the_same_pull_request_reported_by_both_queries_is_not_ambiguous(self):
        """One POST asks lastMergeCommit and commit; both may answer."""
        payload = {
            "results": [
                {MERGE_COMMIT: [{"pullRequestId": 42, "targetRefName": "refs/heads/main", "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT}}]},
                {MERGE_COMMIT: [{"pullRequestId": 42, "targetRefName": "refs/heads/main"}]},
            ]
        }
        identifier, head = pull_request_for_merge_commit(payload, merge_commit=MERGE_COMMIT, target_branch="main")
        self.assertEqual((identifier, head), (42, PR_HEAD_COMMIT))

    def test_a_pull_request_completed_into_another_branch_is_ignored(self):
        payload = self._payload(
            entries=[
                {
                    "pullRequestId": 42,
                    "targetRefName": "refs/heads/release",
                    "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT},
                }
            ]
        )
        with self.assertRaises(EnvironmentApprovalError) as raised:
            pull_request_for_merge_commit(payload, merge_commit=MERGE_COMMIT, target_branch="main")
        self.assertIn("no completed pull request", str(raised.exception).lower())

    def test_an_entry_without_a_target_ref_is_ignored(self):
        payload = self._payload(
            entries=[{"pullRequestId": 42, "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT}}]
        )
        with self.assertRaises(EnvironmentApprovalError):
            pull_request_for_merge_commit(payload, merge_commit=MERGE_COMMIT, target_branch="main")

    def test_an_empty_target_branch_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError):
            pull_request_for_merge_commit(self._payload(), merge_commit=MERGE_COMMIT, target_branch="")

    def test_a_malformed_commit_is_rejected_before_anything_is_searched(self):
        with self.assertRaises(EnvironmentApprovalError):
            pull_request_for_merge_commit(self._payload(), merge_commit="not-a-sha", target_branch="main")


class GitHubPullRequestResolutionTest(unittest.TestCase):
    """The same control on GitHub: a commit on main must trace to a merged pull request."""

    OTHER_COMMIT = "0a1b2c3d" * 5

    @staticmethod
    def _entry(number=42, merged=True, base="main", merge_sha=MERGE_COMMIT, head=PR_HEAD_COMMIT):
        return {
            "number": number,
            "merged_at": "2026-12-07T10:00:00Z" if merged else None,
            "merge_commit_sha": merge_sha,
            "head": {"sha": head},
            "base": {"ref": base},
        }

    def _resolve(self, payload, *, target_branch="main", merge_commit=MERGE_COMMIT):
        return github_pull_request_for_merge_commit(
            payload, merge_commit=merge_commit, target_branch=target_branch
        )

    def test_a_merged_commit_resolves_to_its_pull_request_number_and_head(self):
        self.assertEqual(self._resolve([self._entry()]), (42, PR_HEAD_COMMIT))

    def test_an_open_pull_request_containing_the_commit_is_ignored(self):
        with self.assertRaises(EnvironmentApprovalError) as raised:
            self._resolve([self._entry(merged=False)])
        self.assertIn("no completed pull request", str(raised.exception).lower())

    def test_a_pull_request_merged_into_another_branch_is_ignored(self):
        with self.assertRaises(EnvironmentApprovalError):
            self._resolve([self._entry(base="release")], target_branch="main")

    def test_a_commit_that_is_not_the_merge_result_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError):
            self._resolve([self._entry(merge_sha=self.OTHER_COMMIT)])

    def test_two_merged_pull_requests_are_ambiguous(self):
        with self.assertRaises(EnvironmentApprovalError) as raised:
            self._resolve([self._entry(42), self._entry(43)])
        self.assertIn("ambiguous", str(raised.exception).lower())

    def test_the_target_branch_may_carry_refs_heads(self):
        self.assertEqual(
            self._resolve([self._entry()], target_branch="refs/heads/main"),
            (42, PR_HEAD_COMMIT),
        )

    def test_the_merge_commit_is_compared_case_insensitively(self):
        self.assertEqual(
            self._resolve([self._entry(merge_sha=MERGE_COMMIT.upper())]), (42, PR_HEAD_COMMIT)
        )

    def test_a_payload_that_is_not_a_list_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError):
            self._resolve({"results": []})

    def test_a_malformed_commit_is_rejected(self):
        with self.assertRaises(EnvironmentApprovalError):
            self._resolve([self._entry()], merge_commit="not-a-sha")

    def test_both_hosts_reach_the_same_decision(self):
        azure_payload = PullRequestResolutionTest._payload(None)
        self.assertEqual(
            resolve_pull_request(
                "azure_repos", azure_payload, merge_commit=MERGE_COMMIT, target_branch="main"
            ),
            resolve_pull_request(
                "github", [self._entry()], merge_commit=MERGE_COMMIT, target_branch="main"
            ),
        )
        with self.assertRaises(EnvironmentApprovalError):
            resolve_pull_request(
                "azure_repos", {"results": [{}]}, merge_commit=MERGE_COMMIT, target_branch="main"
            )
        with self.assertRaises(EnvironmentApprovalError):
            resolve_pull_request("github", [], merge_commit=MERGE_COMMIT, target_branch="main")
        # Completed into another branch, then pushed to main: both hosts refuse.
        elsewhere = PullRequestResolutionTest._payload(
            None,
            entries=[
                {
                    "pullRequestId": 42,
                    "targetRefName": "refs/heads/release",
                    "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT},
                }
            ],
        )
        with self.assertRaises(EnvironmentApprovalError):
            resolve_pull_request(
                "azure_repos", elsewhere, merge_commit=MERGE_COMMIT, target_branch="main"
            )
        with self.assertRaises(EnvironmentApprovalError):
            resolve_pull_request(
                "github",
                [self._entry(base="release")],
                merge_commit=MERGE_COMMIT,
                target_branch="main",
            )

    def test_an_unknown_host_is_refused(self):
        with self.assertRaises(EnvironmentApprovalError):
            resolve_pull_request("bitbucket", [], merge_commit=MERGE_COMMIT, target_branch="main")

    def _run_cli(self, *extra, provider="github", payload=None):
        with tempfile.TemporaryDirectory() as tmp:
            query = Path(tmp) / "pulls.json"
            query.write_text(
                json.dumps([self._entry()] if payload is None else payload), encoding="utf-8"
            )
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = ado_main(
                    [
                        "resolve-pull-request",
                        "--query", str(query),
                        "--merge-commit", MERGE_COMMIT,
                        "--provider", provider,
                        *extra,
                        "--json",
                    ]
                )
        return code, out.getvalue()

    def test_the_cli_resolves_a_github_response(self):
        code, out = self._run_cli("--target-branch", "main")
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out),
            {"pull_request_id": 42, "last_merge_source_commit": PR_HEAD_COMMIT},
        )

    def test_the_cli_needs_a_target_branch_for_github(self):
        code, _ = self._run_cli()
        self.assertEqual(code, 2)


    def test_the_cli_needs_a_target_branch_for_azure_repos(self):
        azure = PullRequestResolutionTest._payload(None)
        code, _ = self._run_cli(provider="azure_repos", payload=azure)
        self.assertEqual(code, 2)
        code, out = self._run_cli("--target-branch", "main", provider="azure_repos", payload=azure)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["pull_request_id"], 42)


class PromotionGateTest(unittest.TestCase):
    """What `main` checks before spending an approval granted on a pull request."""

    def _promote(self, evidence, **overrides):
        kwargs = {
            "combined_sha256": APPROVED_FINGERPRINT,
            "pull_request_id": 42,
            "last_merge_source_commit": PR_HEAD_COMMIT,
            "approval_required": True,
            "confirmed_approval": confirmed_approval(),
        }
        kwargs.update(overrides)
        return evaluate_promotion(evidence, **kwargs)

    def test_a_matching_approval_promotes(self):
        decision = self._promote(approved_evidence())
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_APPROVED)
        self.assertEqual(
            decision.checks["publication_fingerprint"]["bound_to"], APPROVED_FINGERPRINT
        )

    def test_content_the_approver_never_saw_is_refused(self):
        """The property the whole system exists for, at the hand-off boundary."""
        decision = self._promote(approved_evidence(), combined_sha256=OTHER_FINGERPRINT)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, "publication_fingerprint_mismatch")

    def test_an_approval_from_a_different_pull_request_is_refused(self):
        decision = self._promote(approved_evidence(), pull_request_id=99)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_PULL_REQUEST_MISMATCH)

    def test_an_approval_for_an_earlier_revision_is_refused(self):
        """Approve rev 1, push rev 2, merge rev 2: the head commit no longer agrees."""
        decision = self._promote(approved_evidence(), last_merge_source_commit="3" * 40)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_SOURCE_COMMIT_MISMATCH)

    def test_evidence_without_a_source_commit_is_refused(self):
        evidence = approved_evidence()
        del evidence["azure_devops"]["source_commit_sha"]
        decision = self._promote(evidence)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_SOURCE_COMMIT_MISSING)

    def test_a_self_approval_is_still_refused_at_promotion(self):
        """Defence in depth: the pull request already refused it, and so does main."""
        evidence = approved_evidence()
        evidence["requested_by"] = evidence["approver"]
        decision = self._promote(evidence)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, GATE_SELF_APPROVAL)

    def test_a_pending_decision_is_refused(self):
        evidence = approved_evidence()
        evidence["status"] = "pending"
        decision = self._promote(evidence)
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, "approval_status_pending")

    def test_unusable_evidence_is_refused_rather_than_raising(self):
        decision = self._promote({"status": "approved"})
        self.assertFalse(decision.ok)

    def test_the_group_check_reports_what_it_did_not_do(self):
        """A pass must never imply membership was resolved in code. It cannot be."""
        decision = self._promote(approved_evidence())
        self.assertEqual(decision.checks["approver_group"], "not_verified_in_code")
        self.assertEqual(
            decision.checks["approval_authority"], AUTHORITY_AZURE_DEVOPS_ENVIRONMENT
        )


class NoApprovalRequiredTest(unittest.TestCase):
    """An unchanged build still has to attest, and the attestation still binds."""

    def _attestation(self, *, combined=APPROVED_FINGERPRINT):
        return build_not_required_attestation(
            publication_fingerprint={"combined_sha256": combined},
            pull_request_id=42,
            commit_sha=MERGE_COMMIT,
            source_commit_sha=PR_HEAD_COMMIT,
            reasons=["no_publication_changes"],
            run_id="4711",
        )

    def test_an_attestation_for_this_content_promotes_without_a_human(self):
        decision = evaluate_promotion(
            self._attestation(),
            combined_sha256=APPROVED_FINGERPRINT,
            pull_request_id=42,
            last_merge_source_commit=PR_HEAD_COMMIT,
            approval_required=False,
        )
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_NOT_REQUIRED)
        self.assertEqual(decision.checks["human_approval"], "not_required_for_this_fingerprint")

    def test_an_attestation_cannot_vouch_for_different_content(self):
        """Otherwise "no approval needed" becomes a way to publish anything."""
        decision = evaluate_promotion(
            self._attestation(),
            combined_sha256=OTHER_FINGERPRINT,
            pull_request_id=42,
            last_merge_source_commit=PR_HEAD_COMMIT,
            approval_required=False,
        )
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_FINGERPRINT_MISMATCH)

    def test_an_attestation_from_another_pull_request_is_refused(self):
        decision = evaluate_promotion(
            self._attestation(),
            combined_sha256=APPROVED_FINGERPRINT,
            pull_request_id=99,
            last_merge_source_commit=PR_HEAD_COMMIT,
            approval_required=False,
        )
        self.assertFalse(decision.ok)

    def test_the_status_says_plainly_that_no_human_decided(self):
        self.assertEqual(self._attestation()["status"], ATTESTATION_STATUS_NOT_REQUIRED)

    def test_an_attestation_needs_a_real_fingerprint(self):
        with self.assertRaises(EnvironmentApprovalError):
            build_not_required_attestation(
                publication_fingerprint={},
                pull_request_id=42,
                commit_sha=MERGE_COMMIT,
                source_commit_sha=PR_HEAD_COMMIT,
            )


class CommandLineTest(unittest.TestCase):
    """The exit codes the pipeline branches on."""

    def _fingerprint_file(self, root: Path, combined: str) -> Path:
        path = root / "fingerprint.json"
        path.write_text(
            json.dumps(
                {
                    "version": "1",
                    "content_sha256": "d" * 64,
                    "render_sha256": "e" * 64,
                    "presentation_sha256": "f" * 64,
                    "combined_sha256": combined,
                }
            ),
            encoding="utf-8",
        )
        return path

    def test_a_matching_promotion_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "governance_approval.v1.json"
            evidence.write_text(json.dumps(approved_evidence()), encoding="utf-8")
            confirmed = root / "confirmed_approval.v1.json"
            confirmed.write_text(json.dumps(confirmed_approval()), encoding="utf-8")
            code = ado_main(
                [
                    "evaluate-promotion",
                    "--evidence", str(evidence),
                    "--head-fingerprint", str(self._fingerprint_file(root, APPROVED_FINGERPRINT)),
                    "--pull-request-id", "42",
                    "--last-merge-source-commit", PR_HEAD_COMMIT,
                    "--approval-required", "true",
                    "--confirmed-approval", str(confirmed),
                    "--json",
                ]
            )
            self.assertEqual(code, 0)

    def test_a_refused_promotion_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = root / "governance_approval.v1.json"
            evidence.write_text(json.dumps(approved_evidence()), encoding="utf-8")
            confirmed = root / "confirmed_approval.v1.json"
            confirmed.write_text(json.dumps(confirmed_approval()), encoding="utf-8")
            code = ado_main(
                [
                    "evaluate-promotion",
                    "--evidence", str(evidence),
                    "--head-fingerprint", str(self._fingerprint_file(root, OTHER_FINGERPRINT)),
                    "--pull-request-id", "42",
                    "--last-merge-source-commit", PR_HEAD_COMMIT,
                    "--approval-required", "true",
                    "--confirmed-approval", str(confirmed),
                    "--json",
                ]
            )
            self.assertEqual(code, 1)

    def test_an_unresolvable_pull_request_exits_two(self):
        """Distinguishable from a refusal: the inputs were unusable, not the approval."""
        with tempfile.TemporaryDirectory() as tmp:
            query = Path(tmp) / "query.json"
            query.write_text(json.dumps({"results": [{}]}), encoding="utf-8")
            code = ado_main(
                [
                    "resolve-pull-request",
                    "--query", str(query),
                    "--merge-commit", MERGE_COMMIT,
                    "--target-branch", "main",
                    "--json",
                ]
            )
            self.assertEqual(code, 2)

    def test_the_approval_id_command_reads_a_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.json"
            path.write_text(json.dumps(timeline()), encoding="utf-8")
            self.assertEqual(
                ado_main(["approval-id", "--timeline", str(path), "--stage", "GovernanceApproval"]),
                0,
            )


class PipelineWiringTest(unittest.TestCase):
    """The pipeline cannot be run here. Its structure can still be wrong on purpose."""

    @classmethod
    def setUpClass(cls):
        cls.text = PIPELINE_PATH.read_text(encoding="utf-8")
        cls.pipeline = yaml.safe_load(cls.text)
        cls.stages = {stage["stage"]: stage for stage in cls.pipeline["stages"]}

    def _validate_steps(self):
        return self.stages["Validate"]["jobs"][0]["steps"]

    def _deployment_steps(self, stage):
        return self.stages[stage]["jobs"][0]["strategy"]["runOnce"]["deploy"]["steps"]

    def test_the_pipeline_parses_and_has_the_three_stages_in_order(self):
        self.assertEqual(
            [stage["stage"] for stage in self.pipeline["stages"]],
            ["Validate", "GovernanceApproval", "Publish"],
        )

    def test_detection_is_named_so_its_output_can_be_read_across_stages(self):
        detect = next(
            step for step in self._validate_steps()
            if step.get("displayName") == "Detect publication changes"
        )
        self.assertEqual(detect["name"], "detect")
        self.assertIn("ApprovalRequired;isOutput=true", detect["powershell"])

    def test_the_approval_stage_condition_reads_that_exact_output(self):
        """A rename on either side would otherwise skip the gate silently."""
        condition = self.stages["GovernanceApproval"]["condition"]
        self.assertIn(
            "dependencies.Validate.outputs['GovernanceApprovalGate.detect.ApprovalRequired']",
            condition,
        )
        self.assertIn("eq(variables['Build.Reason'], 'PullRequest')", condition)

    def test_the_detect_step_does_not_demand_approval_on_a_non_pull_request_build(self):
        """The defect that left no working automated path to production."""
        detect = next(
            step for step in self._validate_steps()
            if step.get("displayName") == "Detect publication changes"
        )
        script = detect["powershell"]
        head, _, _ = script.partition("$cliArgs")
        self.assertIn('if ("$(Build.Reason)" -ne "PullRequest")', head)
        self.assertIn("ApprovalRequired;isOutput=true]false", head)

    def test_the_approval_stage_is_a_deployment_to_the_governance_environment(self):
        job = self.stages["GovernanceApproval"]["jobs"][0]
        self.assertIn("deployment", job)
        self.assertEqual(job["environment"], "docs-studio-governance-approval")
        self.assertEqual(
            self.pipeline["variables"]["governanceApprovalEnvironment"],
            job["environment"],
        )

    def test_the_stage_name_matches_the_identifier_the_timeline_is_searched_for(self):
        self.assertEqual(
            self.pipeline["variables"]["governanceApprovalStage"],
            self.stages["GovernanceApproval"]["stage"],
        )

    def test_the_approval_stage_records_the_approver_and_then_runs_the_gate(self):
        names = [step.get("displayName", "") for step in self._deployment_steps("GovernanceApproval")]
        self.assertLess(
            names.index("Record the Azure DevOps approval as evidence"),
            names.index("Enforce approval gate on the pull request"),
        )

    def test_the_recording_step_is_given_the_job_access_token(self):
        step = next(
            step for step in self._deployment_steps("GovernanceApproval")
            if step.get("displayName") == "Record the Azure DevOps approval as evidence"
        )
        self.assertEqual(step["env"]["SYSTEM_ACCESSTOKEN"], "$(System.AccessToken)")

    def test_publish_resolves_the_pull_request_before_downloading_its_approval(self):
        names = [step.get("displayName", "") for step in self._deployment_steps("Publish")]
        self.assertLess(
            names.index("Resolve the pull request that produced this commit"),
            names.index("Download the approval granted on that pull request"),
        )
        self.assertLess(
            names.index("Download the approval granted on that pull request"),
            names.index("Enforce the approval this build is publishing under"),
        )

    def test_publish_enforces_the_approval_before_it_uploads_anything(self):
        names = [step.get("displayName", "") for step in self._deployment_steps("Publish")]
        self.assertLess(
            names.index("Enforce the approval this build is publishing under"),
            names.index("Publish document bundle to SharePoint"),
        )

    def test_publish_compares_against_a_fingerprint_it_computed_itself(self):
        """Reading the digest out of the evidence would compare it to itself."""
        step = next(
            step for step in self._deployment_steps("Publish")
            if step.get("displayName") == "Enforce the approval this build is publishing under"
        )
        script = step["powershell"]
        self.assertIn("--head-fingerprint", script)
        self.assertIn("publication-fingerprint/publication_fingerprint.head.json", script)
        self.assertIn("--last-merge-source-commit", script)

    def test_the_production_environment_is_not_a_second_approval_cycle(self):
        job = self.stages["Publish"]["jobs"][0]
        self.assertEqual(job["environment"], "docs-studio-production")
        self.assertNotEqual(job["environment"], "docs-studio-governance-approval")

    def test_every_stage_declares_the_governance_variable_group(self):
        for name in ("Validate", "GovernanceApproval", "Publish"):
            with self.subTest(stage=name):
                groups = [
                    entry["group"]
                    for entry in self.stages[name]["variables"]
                    if "group" in entry
                ]
                self.assertIn("docs-studio-governance", groups)
        self.assertIn(
            "docs-studio-governance-secrets",
            [entry.get("group") for entry in self.stages["Publish"]["variables"]],
        )

    def test_every_stage_runs_the_fail_fast_variable_guard(self):
        step_lists = {
            "Validate": self._validate_steps(),
            "GovernanceApproval": self._deployment_steps("GovernanceApproval"),
            "Publish": self._deployment_steps("Publish"),
        }
        for name, steps in step_lists.items():
            with self.subTest(stage=name):
                guard = next(
                    step for step in steps
                    if step.get("template") == "templates/require-variables.yml"
                )
                self.assertIn("APPROVER_GROUP", guard["parameters"]["required"])

    def test_the_publish_stage_requires_the_tenant_secret_up_front(self):
        guard = next(
            step for step in self._deployment_steps("Publish")
            if step.get("template") == "templates/require-variables.yml"
        )
        self.assertIn("SHAREPOINT-CLIENT-SECRET", guard["parameters"]["required"])

    def test_the_retired_variables_are_gone(self):
        """A referenced-but-undeclared variable reaches a command as literal text."""
        for retired in ("APPROVAL_CALLBACK_TOKEN", "POWER_AUTOMATE_FLOW_URL"):
            with self.subTest(variable=retired):
                self.assertNotIn(f"$({retired})", self.text)

    def test_the_retired_scripts_are_not_referenced_and_do_not_exist(self):
        """Dead machinery in a pipeline reads as a control that is still there."""
        for retired in (
            "Wait-ApprovalEvidence.ps1",
            "Invoke-ApprovalRequest.ps1",
            "Resolve-ApprovalEvidencePath.ps1",
            "Record-ApprovalDecision.ps1",
        ):
            with self.subTest(script=retired):
                self.assertNotIn(retired, self.text)
                self.assertFalse((REPO_ROOT / "scripts/approval" / retired).exists())

    def test_the_operator_facing_files_do_not_still_promise_a_callback_token(self):
        """The runbook is where an operator learns which controls exist.

        `teams_approval_workflow.md` is excluded deliberately: it names both
        variables in order to say they are retired, which is the opposite of
        implying they still work.
        """
        for relative in ("docs/operations_guide.md", "examples/approval_config.sample.json"):
            text = (REPO_ROOT / relative).read_text(encoding="utf-8")
            for retired in ("APPROVAL_CALLBACK_TOKEN", "POWER_AUTOMATE_FLOW_URL"):
                with self.subTest(file=relative, variable=retired):
                    self.assertNotIn(retired, text)

    def test_the_sample_approval_config_is_valid_and_names_the_environments(self):
        sample = json.loads(
            (REPO_ROOT / "examples/approval_config.sample.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            sample["azure_devops"]["approval_environment"], "docs-studio-governance-approval"
        )
        self.assertNotIn("power_automate", sample)
        self.assertFalse(sample["teams_notification"]["required"])

    def _step(self, steps, name):
        return next(step for step in steps if step.get("displayName") == name)

    def test_validate_reads_the_platform_profile_before_it_uses_a_pull_request_number(self):
        steps = self._validate_steps()
        names = [step.get("displayName") for step in steps]
        self.assertIn("Read the platform profile", names)
        profile = self._step(steps, "Read the platform profile")
        self.assertIn("docs_studio_publish.platform get repository.host", profile["powershell"])
        index = names.index("Read the platform profile")
        self.assertLess(index, names.index("Collect changed paths"))
        self.assertGreater(index, names.index("Install pinned Python dependencies"))
        users = [i for i, step in enumerate(steps) if "pullRequestNumber" in str(step.get("powershell", ""))
                 and step.get("displayName") != "Read the platform profile"]
        self.assertTrue(users)
        for i in users:
            self.assertLess(index, i)

    def test_github_pull_requests_are_identified_by_their_number(self):
        """On GitHub the internal PullRequestId is not the number in refs/pull/<n>/merge."""
        steps = self._validate_steps()
        profile = self._step(steps, "Read the platform profile")
        script = profile["powershell"]
        github_arm, other_arm = re.search(
            r'-eq "github"\) \{(.*?)\} else \{(.*?)\}', script, re.DOTALL
        ).groups()
        self.assertIn("System.PullRequest.PullRequestNumber", github_arm)
        self.assertNotIn("System.PullRequest.PullRequestId", github_arm)
        self.assertIn("System.PullRequest.PullRequestId", other_arm)
        self.assertNotIn("System.PullRequest.PullRequestNumber", other_arm)
        index = steps.index(profile)
        for step in steps[index + 1:]:
            with self.subTest(step=step.get("displayName")):
                self.assertNotIn("System.PullRequest.PullRequestId", str(step))

    def test_the_pull_request_link_comes_from_the_profile(self):
        step = self._step(self._validate_steps(), "Build approval request payload")
        self.assertIn("docs_studio_publish.platform pull-request-url", step["powershell"])
        self.assertNotIn("/_git/", step["powershell"])

    def test_publish_resolves_with_the_profile_host(self):
        step = self._step(
            self._deployment_steps("Publish"), "Resolve the pull request that produced this commit"
        )
        script = step["powershell"]
        self.assertIn(
            "$repositoryHost = (python -m docs_studio_publish.platform get repository.host", script
        )
        self.assertIn("-Provider $repositoryHost", script)
        self.assertNotRegex(script, r"-Provider\s+(azure_repos|github|\"|')")
        self.assertIn('-TargetBranch "$(Build.SourceBranch)"', step["powershell"])
        self.assertIn("GOVERNANCE_REPOSITORY_TOKEN", step["env"])

    def test_the_resolve_script_supports_both_hosts(self):
        text = (REPO_ROOT / "scripts/approval/Resolve-ApprovedPullRequest.ps1").read_text(encoding="utf-8")
        self.assertIn('ValidateSet("azure_repos","github")', text)
        self.assertIn("/commits/$MergeCommit/pulls", text)
        self.assertIn("GOVERNANCE-REPOSITORY-TOKEN", text)

    def test_the_resolve_script_rejects_an_unlinked_token_macro(self):
        """An undeclared variable arrives as the literal $(NAME), not as empty."""
        text = (REPO_ROOT / "scripts/approval/Resolve-ApprovedPullRequest.ps1").read_text(encoding="utf-8")
        self.assertIn(r"-match '^\$\([A-Za-z0-9_.\-]+\)$'", text)
        self.assertIn("IsNullOrWhiteSpace($GitHubToken)", text)
        self.assertIn("GOVERNANCE-REPOSITORY-TOKEN", text.split("IsNullOrWhiteSpace($GitHubToken)")[1].split("}")[0])

    def test_the_resolve_script_binds_the_target_branch_on_both_hosts(self):
        """The CLI refuses a resolve without --target-branch, for either provider.

        One invocation serves both hosts, so --target-branch reaches the
        azure_repos path as well as the github one.
        """
        text = (REPO_ROOT / "scripts/approval/Resolve-ApprovedPullRequest.ps1").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?s)\[Parameter\(Mandatory = \$true\)\]\s*\[string\]\$TargetBranch")
        self.assertEqual(text.count("resolve-pull-request"), 1)
        invocation = text.split("resolve-pull-request", 1)[1].split("--json", 1)[0]
        self.assertIn("--provider $Provider", invocation)
        self.assertIn("--target-branch $TargetBranch", invocation)

    def test_the_notification_step_carries_no_callback_token(self):
        step = next(
            step for step in self._validate_steps()
            if step.get("displayName") == "Notify approvers in Teams"
        )
        self.assertNotIn("CallbackToken", step["powershell"])
        self.assertIn("Send-ApprovalNotification.ps1", step["powershell"])


class VariableGuardTemplateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = TEMPLATE_PATH.read_text(encoding="utf-8")
        cls.template = yaml.safe_load(cls.text)

    def test_the_template_parses_and_declares_one_step(self):
        self.assertEqual(len(self.template["steps"]), 1)

    def test_values_arrive_through_env_so_secrets_stay_out_of_the_script(self):
        step = self.template["steps"][0]
        self.assertIn("env", step)
        self.assertNotIn("$(APPROVER_GROUP)", step["powershell"])

    def test_both_failure_shapes_are_checked(self):
        script = self.template["steps"][0]["powershell"]
        self.assertIn("unsubstituted", script)
        self.assertIn("empty", script)
        self.assertIn(r"^\$\([A-Za-z0-9_.\-]+\)$", script)

    def test_the_guard_never_prints_a_value(self):
        """It reports the name, the verdict and the length. Never the secret."""
        script = self.template["steps"][0]["powershell"]
        self.assertIn("$($verdict.length) characters", script)
        self.assertNotIn("Write-Host \"$value", script)

    def test_a_problem_exits_non_zero(self):
        self.assertIn("exit 1", self.template["steps"][0]["powershell"])


if __name__ == "__main__":
    unittest.main()
