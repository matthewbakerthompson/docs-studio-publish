"""Tests for output-driven approval gating.

The behaviour these lock down is that approval is demanded whenever a build
changes what gets published, including when no governed content path was
touched, and that the new gate is never weaker than path detection alone.
"""

import json
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.approval import (
    APPROVAL_STATUS_APPROVED,
    REASON_BASELINE_UNAVAILABLE,
    REASON_CONTENT_CHANGED,
    REASON_GOVERNED_PATHS_CHANGED,
    REASON_PRESENTATION_CHANGED,
    REASON_RENDER_CHANGED,
    build_approval_decision,
    build_approval_request,
    detect_publication_changes,
    validate_approval_evidence,
)
from docs_studio_publish.fingerprint import (
    PublicationFingerprint,
    compute_publication_fingerprint,
    content_fingerprint,
    load_publication_fingerprint,
    presentation_fingerprint,
    render_fingerprint,
    write_publication_fingerprint,
)


def sample_model(*, generated_at="2026-01-01T00:00:00Z", statement="Owners must be named."):
    return {
        "version": "v1",
        "schema_version": "1.1.0",
        "generated_at": generated_at,
        "counts": {"principles": 1, "standards": 1, "patterns": 0},
        "principles": [{"id": "EA-01", "title": "Accountability", "statement": "Own it."}],
        "standards": [{"id": "APP-01", "title": "Ownership", "statement": statement}],
        "patterns": [],
        "traceability": {},
    }


def fingerprint(*, content="a", render="b", presentation="c"):
    """Build a fingerprint directly, so detection is tested without a build."""
    return PublicationFingerprint(
        content_sha256=content * 64,
        render_sha256=render * 64,
        presentation_sha256=presentation * 64,
        combined_sha256="f" * 64,
    )


class ContentFingerprintTest(unittest.TestCase):
    def test_fingerprint_ignores_generated_at(self):
        """Two builds of identical content must agree despite differing clocks."""
        early = content_fingerprint(sample_model(generated_at="2026-01-01T00:00:00Z"))
        later = content_fingerprint(sample_model(generated_at="2029-12-31T23:59:59Z"))
        self.assertEqual(early, later)

    def test_fingerprint_changes_when_a_statement_changes(self):
        baseline = content_fingerprint(sample_model())
        edited = content_fingerprint(sample_model(statement="Owners must be named and current."))
        self.assertNotEqual(baseline, edited)

    def test_fingerprint_is_insensitive_to_key_order(self):
        model = sample_model()
        reordered = dict(reversed(list(model.items())))
        self.assertEqual(content_fingerprint(model), content_fingerprint(reordered))


class PresentationFingerprintTest(unittest.TestCase):
    def test_template_edit_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "export.css"
            template.write_text("body { color: black; }", encoding="utf-8")
            before, inputs = presentation_fingerprint(root, ["export.css"])
            self.assertEqual(inputs, ("export.css",))

            template.write_text("body { color: navy; }", encoding="utf-8")
            after, _ = presentation_fingerprint(root, ["export.css"])
            self.assertNotEqual(before, after)

    def test_missing_template_is_omitted_and_deletion_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "export.css").write_text("body {}", encoding="utf-8")
            present, inputs = presentation_fingerprint(root, ["export.css", "absent.html"])
            self.assertEqual(inputs, ("export.css",))

            (root / "export.css").unlink()
            deleted, empty_inputs = presentation_fingerprint(root, ["export.css", "absent.html"])
            self.assertEqual(empty_inputs, ())
            self.assertNotEqual(present, deleted)


class RenderFingerprintTest(unittest.TestCase):
    def _package(self, root: Path, *, generated_at: str, body: str) -> None:
        (root / "publish_evidence").mkdir(parents=True, exist_ok=True)
        (root / "catalog.md").write_text(f"Generated: {generated_at}\n\n{body}", encoding="utf-8")
        (root / "sharepoint_manifest.v1.json").write_text(
            json.dumps({"bundle_hash_sha256": "0" * 64, "generated_at": generated_at}),
            encoding="utf-8",
        )
        (root / "publish_evidence" / "dry_run.json").write_text(
            json.dumps({"at": generated_at}), encoding="utf-8"
        )
        (root / "report.pdf").write_bytes(b"%PDF-1.7 volatile")

    def test_build_timestamp_is_neutralized(self):
        with tempfile.TemporaryDirectory() as tmp_a, tempfile.TemporaryDirectory() as tmp_b:
            first, second = Path(tmp_a), Path(tmp_b)
            self._package(first, generated_at="2026-01-01T00:00:00Z", body="APP-01 Ownership")
            self._package(second, generated_at="2027-06-05T12:30:00Z", body="APP-01 Ownership")

            a, count_a = render_fingerprint(first, generated_at="2026-01-01T00:00:00Z")
            b, count_b = render_fingerprint(second, generated_at="2027-06-05T12:30:00Z")
            self.assertEqual(a, b)
            self.assertEqual(count_a, count_b)

    def test_manifest_evidence_and_binaries_are_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._package(root, generated_at="2026-01-01T00:00:00Z", body="APP-01 Ownership")
            _, count = render_fingerprint(root, generated_at="2026-01-01T00:00:00Z")
            # Only catalog.md qualifies: the manifest, the evidence file, and the
            # PDF are all excluded for being unreproducible.
            self.assertEqual(count, 1)

    def test_body_change_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stamp = "2026-01-01T00:00:00Z"
            self._package(root, generated_at=stamp, body="APP-01 Ownership")
            before, _ = render_fingerprint(root, generated_at=stamp)
            self._package(root, generated_at=stamp, body="APP-01 Ownership (revised)")
            after, _ = render_fingerprint(root, generated_at=stamp)
            self.assertNotEqual(before, after)

    def test_absent_package_yields_empty_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            digest, count = render_fingerprint(Path(tmp) / "missing", generated_at="")
            self.assertEqual(count, 0)
            self.assertTrue(digest)


class PublicationChangeDetectionTest(unittest.TestCase):
    def test_identical_build_needs_no_approval(self):
        head = fingerprint()
        detection = detect_publication_changes(
            head=head, baseline=head, changed_paths=["README.md"]
        )
        self.assertFalse(detection.approval_required)
        self.assertEqual(detection.reasons, ())

    def test_content_change_without_governed_path_requires_approval(self):
        """The gap this gate exists to close: a code change rewriting content."""
        detection = detect_publication_changes(
            head=fingerprint(content="9"),
            baseline=fingerprint(),
            changed_paths=["scripts/build_single_source_doc_system.py"],
        )
        self.assertTrue(detection.approval_required)
        self.assertIn(REASON_CONTENT_CHANGED, detection.reasons)
        self.assertEqual(detection.governed_paths, ())

    def test_render_change_alone_requires_approval(self):
        detection = detect_publication_changes(
            head=fingerprint(render="9"), baseline=fingerprint()
        )
        self.assertTrue(detection.approval_required)
        self.assertIn(REASON_RENDER_CHANGED, detection.reasons)
        self.assertFalse(detection.content_changed)

    def test_presentation_change_alone_requires_approval(self):
        detection = detect_publication_changes(
            head=fingerprint(presentation="9"), baseline=fingerprint()
        )
        self.assertTrue(detection.approval_required)
        self.assertIn(REASON_PRESENTATION_CHANGED, detection.reasons)

    def test_missing_baseline_fails_safe(self):
        detection = detect_publication_changes(head=fingerprint(), baseline=None)
        self.assertTrue(detection.approval_required)
        self.assertIn(REASON_BASELINE_UNAVAILABLE, detection.reasons)
        self.assertFalse(detection.baseline_available)

    def test_governed_path_still_requires_approval_when_output_is_identical(self):
        """The new gate must never be weaker than the path-based one it replaces."""
        head = fingerprint()
        detection = detect_publication_changes(
            head=head,
            baseline=head,
            changed_paths=["docs/EAFoundations/Standards/standards_catalog.v1.csv"],
        )
        self.assertTrue(detection.approval_required)
        self.assertEqual(detection.reasons, (REASON_GOVERNED_PATHS_CHANGED,))


class FingerprintRoundTripTest(unittest.TestCase):
    def test_write_and_load_preserve_every_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "docs" / "single_source" / "export_templates").mkdir(parents=True)
            (root / "docs" / "single_source" / "export_templates" / "export.css").write_text(
                "body {}", encoding="utf-8"
            )
            original = compute_publication_fingerprint(model=sample_model(), repo_root=root)

            path = root / "fingerprint.json"
            write_publication_fingerprint(original, path)
            self.assertEqual(load_publication_fingerprint(path), original)

    def test_from_dict_rejects_a_payload_missing_a_digest(self):
        with self.assertRaises(ValueError):
            PublicationFingerprint.from_dict({"content_sha256": "a" * 64})


class ApprovalRequestReasonTest(unittest.TestCase):
    def _request(self, **overrides):
        kwargs = dict(
            organization="https://dev.azure.com/example",
            project="Architecture",
            repository_id="repo-id",
            pull_request_id=99,
            pull_request_url="https://dev.azure.com/example/_git/repo/pullrequest/99",
            source_branch="refs/heads/feature/parser-fix",
            commit_sha="abc123",
            bundle_hash_sha256="b" * 64,
        )
        kwargs.update(overrides)
        return build_approval_request(**kwargs)

    def test_reason_alone_is_sufficient_grounds(self):
        request = self._request(
            approval_reasons=[REASON_CONTENT_CHANGED],
            publication_fingerprint={"combined_sha256": "d" * 64},
        )
        self.assertEqual(request["governance_changes"]["changed_paths"], [])
        self.assertEqual(request["governance_changes"]["reasons"], [REASON_CONTENT_CHANGED])
        self.assertEqual(
            request["package"]["publication_fingerprint"]["combined_sha256"], "d" * 64
        )

    def test_governed_path_alone_still_works(self):
        request = self._request(governed_paths=["docs/EAFoundations/Standards/a.csv"])
        self.assertEqual(
            request["governance_changes"]["reasons"], [REASON_GOVERNED_PATHS_CHANGED]
        )

    def test_neither_path_nor_reason_is_rejected(self):
        with self.assertRaises(ValueError):
            self._request()


class ApprovalGateFingerprintTest(unittest.TestCase):
    def _approved(self, *, combined="d" * 64):
        return build_approval_decision(
            build_approval_request(
                organization="https://dev.azure.com/example",
                project="Architecture",
                repository_id="repo-id",
                pull_request_id=99,
                pull_request_url="https://dev.azure.com/example/_git/repo/pullrequest/99",
                source_branch="refs/heads/feature/parser-fix",
                commit_sha="abc123",
                bundle_hash_sha256="b" * 64,
                approval_reasons=[REASON_CONTENT_CHANGED],
                publication_fingerprint={"combined_sha256": combined},
                requested_by="dev.user",
            ),
            status=APPROVAL_STATUS_APPROVED,
            approver="manager.user",
            approval_id="teams-approval-1",
        )

    def test_matching_fingerprint_passes(self):
        result = validate_approval_evidence(
            self._approved(),
            commit_sha="abc123",
            bundle_hash_sha256="b" * 64,
            publication_fingerprint_sha256="d" * 64,
        )
        self.assertTrue(result.ok)

    def test_different_fingerprint_is_rejected(self):
        """An approval must not carry over to content that changed after it."""
        result = validate_approval_evidence(
            self._approved(),
            commit_sha="abc123",
            bundle_hash_sha256="b" * 64,
            publication_fingerprint_sha256="e" * 64,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "publication_fingerprint_mismatch")

    def test_absent_fingerprint_in_evidence_is_rejected(self):
        result = validate_approval_evidence(
            self._approved(combined=""),
            commit_sha="abc123",
            bundle_hash_sha256="b" * 64,
            publication_fingerprint_sha256="d" * 64,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "publication_fingerprint_missing")

    def test_fingerprint_check_is_opt_in(self):
        """Existing callers that pass no fingerprint keep working unchanged."""
        result = validate_approval_evidence(
            self._approved(), commit_sha="abc123", bundle_hash_sha256="b" * 64
        )
        self.assertTrue(result.ok)


if __name__ == "__main__":
    unittest.main()
