import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.approval import (
    APPROVAL_STATUS_APPROVED,
    APPROVAL_STATUS_REJECTED,
    ApprovalGateResult,
    approval_evidence_path,
    approval_history_path,
    build_approval_decision,
    build_approval_request,
    check_approval_gate,
    detect_governance_changes,
    is_governance_path,
    load_approval_history,
    next_revision_context,
    normalize_repo_path,
    record_approval_decision,
    validate_approval_evidence,
    write_approval_evidence,
)
from docs_studio_publish.approval_cli import main as approval_cli_main


class ApprovalPathDetectionTest(unittest.TestCase):
    def test_normalize_repo_path(self):
        self.assertEqual(
            normalize_repo_path(".\\docs\\EAFoundations\\Principles\\README.md"),
            "docs/EAFoundations/Principles/README.md",
        )
        self.assertEqual(
            normalize_repo_path("./DocsStudio/EAFoundations/Standards/foo.md"),
            "DocsStudio/EAFoundations/Standards/foo.md",
        )

    def test_governed_paths_require_obvious_content_folders(self):
        governed = [
            "docs/EAFoundations/Principles/principles_summary.md",
            "docs/EAFoundations/Standards/standards_catalog.v1.csv",
            "docs/EAFoundations/Patterns/pattern_template.v1.md",
            "DocsStudio/EAFoundations/Principles/business_strategy/BSA-01.v1.md",
            "DocsStudio/EAFoundations/Standards/data/DATA-01.v1.md",
            "DocsStudio/EAFoundations/Patterns/PAT-001.v1.md",
        ]
        for path in governed:
            with self.subTest(path=path):
                self.assertTrue(is_governance_path(path))

    def test_non_governed_paths_do_not_require_approval(self):
        non_governed = [
            "README.md",
            "docs/developer_guide.md",
            "docs/single_source/chunks/cross/governance/approval_record.v1.md",
            "docs/EAFoundations/_inherited_archport/standards_planning.md",
            "scripts/build_single_source_doc_system.py",
            "backstage/catalog/catalog-info.yaml",
            "docs_studio_publish/approval.py",
        ]
        for path in non_governed:
            with self.subTest(path=path):
                self.assertFalse(is_governance_path(path))

    def test_detect_governance_changes_only_when_governed_paths_change(self):
        detection = detect_governance_changes(
            [
                "README.md",
                "docs/EAFoundations/Standards/standards_catalog.v1.csv",
            ]
        )
        self.assertTrue(detection.approval_required)
        self.assertEqual(
            detection.governed_paths,
            ("docs/EAFoundations/Standards/standards_catalog.v1.csv",),
        )

    def test_detect_governance_changes_false_for_engineering_only_changes(self):
        detection = detect_governance_changes(
            [
                "docs_studio_publish/sharepoint.py",
                "docs/single_source/templates/export.html",
            ]
        )
        self.assertFalse(detection.approval_required)
        self.assertEqual(detection.governed_paths, ())


class ApprovalPayloadTest(unittest.TestCase):
    def test_build_approval_request_binds_commit_and_package_hash(self):
        request = build_approval_request(
            organization="https://dev.azure.com/example",
            project="Architecture",
            repository_id="repo-id",
            pull_request_id=42,
            pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
            source_branch="refs/heads/feature/governance-update",
            commit_sha="abc123",
            bundle_hash_sha256="b" * 64,
            governed_paths=["docs/EAFoundations/Principles/principles_summary.md"],
            dry_run_evidence_path="artifacts/doc_system/sharepoint_package/publish_evidence/dry_run.json",
            requested_by="dev.user",
            approver_group="EA Leadership",
        )

        self.assertEqual(request["azure_devops"]["commit_sha"], "abc123")
        self.assertEqual(request["package"]["bundle_hash_sha256"], "b" * 64)
        self.assertEqual(
            request["governance_changes"]["changed_paths"],
            ["docs/EAFoundations/Principles/principles_summary.md"],
        )
        self.assertEqual(request["status"], "pending")

    def test_build_approval_decision_records_approver_and_id(self):
        request = build_approval_request(
            organization="https://dev.azure.com/example",
            project="Architecture",
            repository_id="repo-id",
            pull_request_id=42,
            pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
            source_branch="refs/heads/feature/governance-update",
            commit_sha="abc123",
            bundle_hash_sha256="b" * 64,
            governed_paths=["docs/EAFoundations/Patterns/pattern_template.v1.md"],
        )
        decision = build_approval_decision(
            request,
            status=APPROVAL_STATUS_APPROVED,
            approver="manager.user",
            approval_id="teams-approval-001",
            power_automate_run_id="pa-run-001",
        )

        self.assertEqual(decision["status"], APPROVAL_STATUS_APPROVED)
        self.assertEqual(decision["approver"], "manager.user")
        self.assertEqual(decision["approval_id"], "teams-approval-001")
        self.assertEqual(decision["evidence"]["power_automate_run_id"], "pa-run-001")


class ApprovalGateTest(unittest.TestCase):
    def test_validate_approval_evidence_requires_matching_commit_and_hash(self):
        evidence = build_approval_decision(
            build_approval_request(
                organization="https://dev.azure.com/example",
                project="Architecture",
                repository_id="repo-id",
                pull_request_id=42,
                pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
                source_branch="refs/heads/feature/governance-update",
                commit_sha="abc123",
                bundle_hash_sha256="c" * 64,
                governed_paths=["docs/EAFoundations/Standards/standards_catalog.v1.csv"],
                # Required now: the gate compares author to approver, and a
                # missing author is a rejection rather than a pass.
                requested_by="dev.user",
            ),
            status=APPROVAL_STATUS_APPROVED,
            approver="manager.user",
            approval_id="teams-approval-002",
        )

        ok = validate_approval_evidence(evidence, commit_sha="abc123", bundle_hash_sha256="c" * 64)
        self.assertTrue(ok.ok)
        self.assertEqual(ok.reason, "approved")

        mismatch_commit = validate_approval_evidence(
            evidence,
            commit_sha="def456",
            bundle_hash_sha256="c" * 64,
        )
        self.assertFalse(mismatch_commit.ok)
        self.assertEqual(mismatch_commit.reason, "commit_sha_mismatch")

        mismatch_hash = validate_approval_evidence(
            evidence,
            commit_sha="abc123",
            bundle_hash_sha256="d" * 64,
        )
        self.assertFalse(mismatch_hash.ok)
        self.assertEqual(mismatch_hash.reason, "bundle_hash_mismatch")

    def test_validate_approval_evidence_rejects_non_approved_status(self):
        evidence = build_approval_decision(
            build_approval_request(
                organization="https://dev.azure.com/example",
                project="Architecture",
                repository_id="repo-id",
                pull_request_id=42,
                pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
                source_branch="refs/heads/feature/governance-update",
                commit_sha="abc123",
                bundle_hash_sha256="c" * 64,
                governed_paths=["docs/EAFoundations/Standards/standards_catalog.v1.csv"],
            ),
            status=APPROVAL_STATUS_REJECTED,
            approver="manager.user",
            approval_id="teams-approval-003",
        )

        result = validate_approval_evidence(evidence, commit_sha="abc123", bundle_hash_sha256="c" * 64)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "approval_status_rejected")

    def test_check_approval_gate_reads_evidence_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence_path = Path(tmp) / "approval_evidence.json"
            evidence = build_approval_decision(
                build_approval_request(
                    organization="https://dev.azure.com/example",
                    project="Architecture",
                    repository_id="repo-id",
                    pull_request_id=42,
                    pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
                    source_branch="refs/heads/feature/governance-update",
                    commit_sha="abc123",
                    bundle_hash_sha256="e" * 64,
                    governed_paths=["DocsStudio/EAFoundations/Principles/BSA-01.v1.md"],
                    requested_by="dev.user",
                ),
                status=APPROVAL_STATUS_APPROVED,
                approver="manager.user",
                approval_id="teams-approval-004",
            )
            write_approval_evidence(evidence, evidence_path)

            result = check_approval_gate(
                evidence_path,
                commit_sha="abc123",
                bundle_hash_sha256="e" * 64,
            )

        self.assertTrue(result.ok)
        self.assertIsInstance(result, ApprovalGateResult)


class RevisionChainTest(unittest.TestCase):
    def test_approval_evidence_path_is_keyed_by_pr_and_commit(self):
        path = approval_evidence_path(
            base_dir=Path("approval_evidence"),
            pull_request_id=42,
            commit_sha="abc123",
        )
        self.assertEqual(path.name, "pr-42-abc123.json")

    def test_next_revision_includes_prior_rejection_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            history_dir = Path(tmp)
            history_path = approval_history_path(base_dir=history_dir, pull_request_id=42)
            rejected = build_approval_decision(
                build_approval_request(
                    organization="https://dev.azure.com/example",
                    project="Architecture",
                    repository_id="repo-id",
                    pull_request_id=42,
                    pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
                    source_branch="refs/heads/feature/governance-update",
                    commit_sha="abc123",
                    bundle_hash_sha256="a" * 64,
                    governed_paths=["docs/EAFoundations/Standards/standards_catalog.v1.csv"],
                    revision=1,
                ),
                status=APPROVAL_STATUS_REJECTED,
                approver="manager.user",
                approval_id="teams-approval-001",
                comments="Clarify control mapping.",
            )
            record_approval_decision(
                rejected,
                evidence_path=history_dir / "pr-42-abc123.json",
                history_dir=history_dir,
            )

            context = next_revision_context(history_path, pull_request_id=42)

        self.assertEqual(context["revision"], 2)
        self.assertEqual(context["supersedes_approval_id"], "teams-approval-001")
        self.assertEqual(context["prior_rejection_comments"], "Clarify control mapping.")

    def test_record_approval_decision_appends_history_without_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            history_dir = Path(tmp)
            first = build_approval_decision(
                build_approval_request(
                    organization="https://dev.azure.com/example",
                    project="Architecture",
                    repository_id="repo-id",
                    pull_request_id=7,
                    pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/7",
                    source_branch="refs/heads/feature/governance-update",
                    commit_sha="first",
                    bundle_hash_sha256="b" * 64,
                    governed_paths=["docs/EAFoundations/Patterns/pattern_template.v1.md"],
                    revision=1,
                ),
                status=APPROVAL_STATUS_REJECTED,
                approver="manager.user",
                approval_id="teams-approval-101",
                comments="Needs rewrite.",
            )
            record_approval_decision(
                first,
                evidence_path=history_dir / "pr-7-first.json",
                history_dir=history_dir,
            )

            second = build_approval_decision(
                build_approval_request(
                    organization="https://dev.azure.com/example",
                    project="Architecture",
                    repository_id="repo-id",
                    pull_request_id=7,
                    pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/7",
                    source_branch="refs/heads/feature/governance-update",
                    commit_sha="second",
                    bundle_hash_sha256="c" * 64,
                    governed_paths=["docs/EAFoundations/Patterns/pattern_template.v1.md"],
                    revision=2,
                    supersedes_approval_id="teams-approval-101",
                ),
                status=APPROVAL_STATUS_APPROVED,
                approver="manager.user",
                approval_id="teams-approval-102",
            )
            record_approval_decision(
                second,
                evidence_path=history_dir / "pr-7-second.json",
                history_dir=history_dir,
            )

            history_path = approval_history_path(base_dir=history_dir, pull_request_id=7)
            history = load_approval_history(history_path)

        self.assertEqual(len(history["records"]), 2)
        self.assertEqual(history["records"][0]["status"], "rejected")
        self.assertEqual(history["records"][1]["status"], "approved")


class ApprovalCliTest(unittest.TestCase):
    def test_detect_cli_emits_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths_file = Path(tmp) / "changed.txt"
            paths_file.write_text(
                "README.md\ndocs/EAFoundations/Patterns/pattern_template.v1.md\n",
                encoding="utf-8",
            )
            exit_code = approval_cli_main(
                [
                    "detect",
                    "--paths-file",
                    str(paths_file),
                    "--json",
                ]
            )

        self.assertEqual(exit_code, 0)

    def test_check_gate_cli_returns_non_zero_on_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            evidence_path = Path(tmp) / "approval_evidence.json"
            evidence = build_approval_decision(
                build_approval_request(
                    organization="https://dev.azure.com/example",
                    project="Architecture",
                    repository_id="repo-id",
                    pull_request_id=42,
                    pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
                    source_branch="refs/heads/feature/governance-update",
                    commit_sha="abc123",
                    bundle_hash_sha256="f" * 64,
                    governed_paths=["docs/EAFoundations/Principles/principles_summary.md"],
                ),
                status=APPROVAL_STATUS_APPROVED,
                approver="manager.user",
                approval_id="teams-approval-005",
            )
            write_approval_evidence(evidence, evidence_path)

            exit_code = approval_cli_main(
                [
                    "check-gate",
                    "--evidence",
                    str(evidence_path),
                    "--commit-sha",
                    "different-commit",
                    "--bundle-hash-sha256",
                    "f" * 64,
                    "--json",
                ]
            )

        self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
