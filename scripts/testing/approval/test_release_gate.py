"""The publishing build checks an approval with Azure DevOps, not with a file.

The approval evidence a publish spends is a JSON file that a pull request's run
wrote. Anyone who can edit that run's pipeline file can write any JSON they
like, so nothing in the file may be the reason a publish is allowed. These tests
hold the two facts the publishing build establishes for itself:

  * whether this publish needs an approval at all, by comparing it with the
    commit that was last deployed to the production environment;
  * when it does, which run was approved, under which approval id and by whom,
    read back from Azure DevOps.

The PowerShell scripts are run for real against a local stand-in for the Azure
DevOps REST API. That proves the calls they make and how they read the answers.
It does not prove that Azure DevOps answers in exactly these shapes: no run of
this pipeline has confirmed that yet.
"""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

from docs_studio_publish.ado_approval import (
    PROMOTION_APPROVAL_MISMATCH,
    PROMOTION_APPROVAL_REQUIRED,
    PROMOTION_APPROVAL_UNCONFIRMED,
    PROMOTION_APPROVED,
    PROMOTION_NOT_REQUIRED,
    EnvironmentApprovalError,
    build_not_required_attestation,
    evaluate_promotion,
)
from docs_studio_publish.ado_approval_cli import main as ado_main
from docs_studio_publish.ado_deployments import (
    approved_run,
    confirm_approval,
    confirm_run,
    deployed_run_ids,
    deployment_history,
    find_environment_id,
    held_register,
)
from docs_studio_publish.approval import GATE_SELF_APPROVAL
from docs_studio_publish.approval_cli import main as approval_main

from .test_environment_approval import (
    APPROVED_FINGERPRINT,
    BUNDLE_HASH,
    MERGE_COMMIT,
    PR_HEAD_COMMIT,
    approvals_payload,
    approved_evidence,
    confirmed_approval,
    pending_request,
    timeline,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
PIPELINE_PATH = REPO_ROOT / "azure-pipelines/governance-approval.yml"
APPROVAL_ENVIRONMENT = "docs-studio-governance-approval"
PRODUCTION_ENVIRONMENT = "docs-studio-production"
DEFINITION = 12
PUBLISHED_COMMIT = "9c8b7a65" * 5


def forged(status, **extra):
    """Evidence nobody granted, complete enough to satisfy every field check.

    Written by hand on purpose. These are the files an earlier version of the
    gate accepted.
    """
    return {
        "version": "1.1",
        "status": status,
        "azure_devops": {
            "pull_request_id": 42,
            "source_commit_sha": PR_HEAD_COMMIT,
            "commit_sha": MERGE_COMMIT,
        },
        "package": {
            "publication_fingerprint": {"combined_sha256": APPROVED_FINGERPRINT},
            "bundle_hash_sha256": BUNDLE_HASH,
        },
        **extra,
    }


FORGED_APPROVAL = {
    "approval_id": "made-up",
    "approver": "someone.senior@example.com",
    "requested_by": "dev.user@example.com",
}


def promote(evidence, **overrides):
    kwargs = {
        "combined_sha256": APPROVED_FINGERPRINT,
        "pull_request_id": 42,
        "last_merge_source_commit": PR_HEAD_COMMIT,
        "approval_required": True,
        "confirmed_approval": None,
    }
    kwargs.update(overrides)
    return evaluate_promotion(evidence, **kwargs)


def deployment(run_id, *, finished="2026-12-10T10:00:00Z", result="succeeded",
               definition=DEFINITION, environment=7):
    return {
        "id": 1000 + run_id,
        "environmentId": environment,
        "definition": {"id": definition, "name": "governance"},
        "owner": {"id": run_id, "name": f"2026.{run_id}"},
        "stageName": "GovernanceApproval",
        "result": result,
        "finishTime": finished,
    }


def build(run_id, *, branch="refs/pull/42/merge", definition=DEFINITION, status="completed",
          result="succeeded", version=MERGE_COMMIT, requested_for="dev.user@example.com"):
    return {
        "id": run_id,
        "definition": {"id": definition},
        "sourceBranch": branch,
        "sourceVersion": version,
        "status": status,
        "result": result,
        "requestedFor": {"uniqueName": requested_for, "displayName": "Dev User"},
    }


class ForgedEvidenceTest(unittest.TestCase):
    """A file is never enough, however complete it is."""

    def test_a_forged_no_approval_needed_is_refused_when_this_build_needs_one(self):
        decision = promote(forged("not_required"))
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_APPROVAL_REQUIRED)

    def test_a_forged_approval_is_refused_when_azure_devops_confirmed_none(self):
        decision = promote(forged("approved", **FORGED_APPROVAL))
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_APPROVAL_UNCONFIRMED)

    def test_a_forged_approval_is_refused_when_the_confirmed_one_is_another(self):
        decision = promote(
            forged("approved", **FORGED_APPROVAL), confirmed_approval=confirmed_approval()
        )
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_APPROVAL_MISMATCH)

    def test_the_caller_has_to_say_whether_an_approval_is_needed(self):
        """No default: a caller that forgets must not get the permissive answer."""
        with self.assertRaises(TypeError):
            evaluate_promotion(
                approved_evidence(),
                combined_sha256=APPROVED_FINGERPRINT,
                pull_request_id=42,
                last_merge_source_commit=PR_HEAD_COMMIT,
            )


class ConfirmedApprovalBindingTest(unittest.TestCase):
    """Each field the evidence states is compared with what Azure DevOps said."""

    def test_the_approval_azure_devops_confirmed_promotes(self):
        decision = promote(approved_evidence(), confirmed_approval=confirmed_approval())
        self.assertTrue(decision.ok, decision.to_dict())
        self.assertEqual(decision.reason, PROMOTION_APPROVED)
        self.assertEqual(decision.checks["confirmed_with"], "azure_devops_api")

    def _refused_field(self, confirmed=None, evidence=None):
        decision = promote(
            evidence or approved_evidence(), confirmed_approval=confirmed or confirmed_approval()
        )
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_APPROVAL_MISMATCH)
        return decision.checks["mismatched"]

    def test_another_approval_id_is_refused(self):
        self.assertIn("approval_id", self._refused_field(confirmed_approval(approval_id="approval-9")))

    def test_another_run_is_refused(self):
        self.assertIn("run_id", self._refused_field(confirmed_approval(run_id=9999)))

    def test_another_approver_is_refused(self):
        evidence = approved_evidence()
        evidence["approver"] = "someone.senior@example.com"
        self.assertIn("approver", self._refused_field(evidence=evidence))

    def test_a_confirmation_for_another_pull_request_is_refused(self):
        self.assertIn("pull_request_id", self._refused_field(confirmed_approval(pull_request_id=41)))

    def test_the_person_who_started_the_run_cannot_be_its_approver(self):
        """`requested_by` in the file could name somebody else; the run cannot."""
        decision = promote(
            approved_evidence(),
            confirmed_approval=confirmed_approval(requested_for="lead.architect@example.com"),
        )
        self.assertFalse(decision.ok)
        self.assertEqual(decision.reason, GATE_SELF_APPROVAL)

    def test_a_confirmation_that_is_not_one_is_refused(self):
        for value in ({}, {"approval": {}}, "approved"):
            with self.subTest(value=value):
                self.assertFalse(promote(approved_evidence(), confirmed_approval=value).ok)

    def test_an_unchanged_publish_needs_no_confirmation(self):
        attestation = build_not_required_attestation(
            publication_fingerprint={"combined_sha256": APPROVED_FINGERPRINT},
            pull_request_id=42,
            commit_sha=MERGE_COMMIT,
            source_commit_sha=PR_HEAD_COMMIT,
        )
        decision = promote(attestation, approval_required=False)
        self.assertTrue(decision.ok)
        self.assertEqual(decision.reason, PROMOTION_NOT_REQUIRED)

    def test_evidence_claiming_an_approval_is_confirmed_even_when_none_is_needed(self):
        decision = promote(forged("approved", **FORGED_APPROVAL), approval_required=False)
        self.assertEqual(decision.reason, PROMOTION_APPROVAL_UNCONFIRMED)


class EnvironmentLookupTest(unittest.TestCase):
    def test_the_environment_is_matched_by_its_whole_name(self):
        payload = {"value": [
            {"id": 8, "name": "docs-studio-production-old"},
            {"id": 7, "name": "docs-studio-production"},
        ]}
        self.assertEqual(find_environment_id(payload, name=PRODUCTION_ENVIRONMENT), 7)

    def test_a_bare_list_is_read_like_a_wrapped_one(self):
        self.assertEqual(find_environment_id([{"id": 7, "name": "x"}], name="x"), 7)

    def test_an_environment_that_is_not_visible_names_the_permission(self):
        with self.assertRaises(EnvironmentApprovalError) as raised:
            find_environment_id({"value": []}, name=PRODUCTION_ENVIRONMENT)
        self.assertIn("Reader", str(raised.exception))


class DeployedRunsTest(unittest.TestCase):
    def _ids(self, *records):
        return deployed_run_ids({"value": list(records)}, environment_id=7, definition_id=DEFINITION)

    def test_the_latest_successful_deployment_comes_first_in_any_order(self):
        self.assertEqual(
            self._ids(
                deployment(1, finished="2026-12-01T10:00:00Z"),
                deployment(3, finished="2026-12-10T10:00:00.5Z"),
                deployment(2, finished="2026-12-05T10:00:00Z"),
            ),
            [3, 2, 1],
        )

    def test_only_a_deployment_that_finished_well_counts(self):
        records = [
            deployment(index, result=result)
            for index, result in enumerate(
                ["failed", "canceled", "skipped", "abandoned", None, "succeededWithIssues"], 1
            )
        ]
        self.assertEqual(self._ids(*records), [6])

    def test_another_pipeline_or_environment_does_not_count(self):
        self.assertEqual(
            self._ids(deployment(1, definition=99), deployment(2, environment=8)), []
        )

    def test_a_record_with_no_finish_time_does_not_count(self):
        self.assertEqual(self._ids(deployment(1, finished=None)), [])


class DeploymentHistoryTest(unittest.TestCase):
    """What the register asks: every run that may have written to it."""

    def _history(self, *records):
        return deployment_history(
            {"value": list(records)}, environment_id=7, definition_id=DEFINITION
        )

    def test_a_deployment_that_failed_is_listed_and_not_called_a_publish(self):
        self.assertEqual(
            self._history(
                deployment(1, finished="2026-12-01T10:00:00Z"),
                deployment(2, finished="2026-12-02T10:00:00Z", result="failed"),
                deployment(3, finished="2026-12-03T10:00:00Z", result="canceled"),
            ),
            [
                {"run_id": 3, "published": False},
                {"run_id": 2, "published": False},
                {"run_id": 1, "published": True},
            ],
        )

    def test_a_run_published_when_any_of_its_attempts_did(self):
        self.assertEqual(
            self._history(
                deployment(1, finished="2026-12-01T10:00:00Z"),
                deployment(1, finished="2026-12-02T10:00:00Z", result="failed"),
            ),
            [{"run_id": 1, "published": True}],
        )

    def test_a_deployment_that_never_ran_is_left_out(self):
        self.assertEqual(
            self._history(
                deployment(1, result="skipped"), deployment(2, finished=None, result=None),
                deployment(3, definition=99), deployment(4, environment=8),
            ),
            [],
        )


class HeldRegisterTest(unittest.TestCase):
    """Which register a run holds, when it may be continued."""

    def _held(self, names=("publication-register-1-1",), **overrides):
        record = {**build(60, branch="refs/heads/main"), **overrides}
        return held_register(
            record, {"value": [{"name": name} for name in names]},
            run_id=60, definition_id=DEFINITION, source_branch="refs/heads/main",
        )

    def test_the_newest_attempt_is_the_one_named(self):
        names = ["publication-register-1-2", "publish-evidence-3-1", "publication-register-1-10"]
        self.assertEqual(self._held(names), "publication-register-1-10")
        self.assertEqual(
            self._held([*names, "publication-register-2-1"]), "publication-register-2-1"
        )

    def test_a_name_that_only_looks_like_one_is_not_used(self):
        """The name becomes a folder and a pipeline variable."""
        self.assertEqual(
            self._held(("publication-register-1", "x-publication-register-1-1",
                        "publication-register-1-1/../..", "publication-register-1-1\n")),
            "",
        )

    def test_a_run_of_anything_else_holds_nothing_to_continue(self):
        for label, change in {
            "another branch": {"sourceBranch": "refs/pull/42/merge"},
            "another pipeline": {"definition": {"id": 99}},
            "a deleted run": {"deleted": True},
        }.items():
            with self.subTest(label):
                self.assertEqual(self._held(**change), "")


class RunConfirmationTest(unittest.TestCase):
    """The deployment history names a run; the build record says what it was."""

    def _confirm(self, record, **overrides):
        kwargs = {"run_id": 4711, "definition_id": DEFINITION, "source_branch": "refs/heads/main"}
        kwargs.update(overrides)
        return confirm_run(record, **kwargs)

    def test_a_matching_run_yields_its_commit_and_requester(self):
        run = self._confirm(build(4711, branch="refs/heads/main", version=PUBLISHED_COMMIT))
        self.assertEqual((run.run_id, run.source_version), (4711, PUBLISHED_COMMIT))
        self.assertEqual(run.requested_for, "dev.user@example.com")

    def test_a_run_of_anything_else_is_refused(self):
        for label, record in {
            "other run": build(1, branch="refs/heads/main"),
            "other pipeline": build(4711, branch="refs/heads/main", definition=99),
            "other branch": build(4711, branch="refs/heads/feature"),
            "no commit": build(4711, branch="refs/heads/main", version=""),
        }.items():
            with self.subTest(label), self.assertRaises(EnvironmentApprovalError):
                self._confirm(record)


class ApprovedRunTest(unittest.TestCase):
    """Which run of this pull request a person approved."""

    def _run(self, records, builds):
        return approved_run(
            {"value": records},
            {"value": builds},
            environment_id=7,
            definition_id=DEFINITION,
            pull_request_id=42,
        )

    def test_the_newest_approved_run_is_chosen_not_the_newest_run(self):
        """A later run that nobody approved cannot supply the evidence."""
        run = self._run(
            [deployment(10, finished="2026-12-01T10:00:00Z"),
             deployment(11, finished="2026-12-02T10:00:00Z")],
            [build(12), build(11), build(10)],
        )
        self.assertEqual(run.run_id, 11)

    def test_an_approval_on_another_pull_request_is_not_borrowed(self):
        with self.assertRaises(EnvironmentApprovalError) as raised:
            self._run([deployment(10)], [build(10, branch="refs/pull/41/merge")])
        self.assertIn("42", str(raised.exception))

    def test_a_run_that_did_not_finish_cleanly_is_not_used(self):
        for status, result in (
            ("inProgress", None), ("completed", "partiallySucceeded"), ("completed", "failed"),
        ):
            with self.subTest(result=result), self.assertRaises(EnvironmentApprovalError):
                self._run([deployment(10)], [build(10, status=status, result=result)])


class ConfirmApprovalTest(unittest.TestCase):
    def _confirm(self, **overrides):
        kwargs = {
            "run": confirm_run(
                build(4711), run_id=4711, definition_id=DEFINITION,
                source_branch="refs/pull/42/merge",
            ),
            "timeline": timeline(),
            "approvals": approvals_payload(),
            "environment": APPROVAL_ENVIRONMENT,
            "stage": "GovernanceApproval",
            "pull_request_id": 42,
        }
        kwargs.update(overrides)
        return confirm_approval(**kwargs)

    def test_it_produces_what_the_gate_compares_against(self):
        decision = promote(approved_evidence(), confirmed_approval=self._confirm())
        self.assertTrue(decision.ok, decision.to_dict())

    def test_a_rejected_approval_confirms_nothing(self):
        with self.assertRaises(EnvironmentApprovalError):
            self._confirm(approvals=approvals_payload(status="rejected"))

    def test_a_stage_nobody_gated_confirms_nothing(self):
        with self.assertRaises(EnvironmentApprovalError):
            self._confirm(timeline=timeline(checkpoint=False))


class PromotionCommandTest(unittest.TestCase):
    """The exit code the pipeline branches on, for the two forged files."""

    def _run(self, evidence, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
            (root / "confirmed.json").write_text(json.dumps(confirmed_approval()), encoding="utf-8")
            (root / "head.json").write_text(json.dumps({
                "content_sha256": "1" * 64, "presentation_sha256": "2" * 64,
                "render_sha256": "3" * 64, "combined_sha256": APPROVED_FINGERPRINT,
            }), encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = ado_main([
                    "evaluate-promotion",
                    "--evidence", str(root / "evidence.json"),
                    "--head-fingerprint", str(root / "head.json"),
                    "--pull-request-id", "42",
                    "--last-merge-source-commit", PR_HEAD_COMMIT,
                    *[item.replace("@", str(root) + os.sep) for item in extra],
                    "--json",
                ])
            return code, out.getvalue()

    def test_both_forged_files_exit_non_zero(self):
        for evidence in (forged("not_required"), forged("approved", **FORGED_APPROVAL)):
            with self.subTest(status=evidence["status"]):
                code, _ = self._run(evidence, "--approval-required", "true")
                self.assertEqual(code, 1)

    def test_the_confirmed_approval_exits_zero(self):
        code, out = self._run(
            approved_evidence(),
            "--approval-required", "true", "--confirmed-approval", "@confirmed.json",
        )
        self.assertEqual(code, 0, out)

    def test_a_confirmation_file_that_was_never_written_is_a_refusal(self):
        code, _ = self._run(
            approved_evidence(),
            "--approval-required", "true", "--confirmed-approval", "@missing.json",
        )
        self.assertNotEqual(code, 0)

    def test_leaving_out_whether_approval_is_needed_is_an_error(self):
        with self.assertRaises(SystemExit):
            self._run(approved_evidence())


class ByteOrderMarkTest(unittest.TestCase):
    """Windows PowerShell starts a UTF-8 file with a byte-order mark.

    The hosted agent's `powershell:` steps run that PowerShell, so every file it
    hands to Python starts with one.
    """

    def test_a_response_powershell_saved_is_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "timeline.json"
            path.write_text(json.dumps(timeline()), encoding="utf-8-sig")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = ado_main(
                    ["approval-id", "--timeline", str(path), "--stage", "GovernanceApproval"]
                )
        self.assertEqual(code, 0)

    def test_the_first_changed_path_is_still_recognised_as_governed(self):
        """A pull request changing only one governed file has only a first path."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "changed_paths.txt"
            path.write_text("standards/api.md\n", encoding="utf-8-sig")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                approval_main(["detect", "--paths-file", str(path), "--json"])
        detection = json.loads(out.getvalue())
        self.assertTrue(detection["approval_required"])
        self.assertEqual(detection["governed_paths"], ["standards/api.md"])


class FakeAzureDevOps(BaseHTTPRequestHandler):
    """Answers the handful of REST calls the approval scripts make."""

    def log_message(self, *args):
        pass

    def _reply(self, payload, status=200, headers=()):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        world = self.server.world
        # Closing with the body unread resets the connection, and the script sees
        # an abort instead of the answer.
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        url = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        world.setdefault("calls", []).append((self.command, url.path, query))
        if self.headers.get("Authorization") != "Bearer job-token":
            return self._reply({"message": "no token"}, 401)
        prefix = "/org/Architecture/_apis/"
        route = url.path[len(prefix):] if url.path.startswith(prefix) else ""
        if route == "pipelines/environments":
            return self._reply({"value": world["environments"]})
        if route.endswith("/environmentdeploymentrecords"):
            pages = world["deployments"].get(int(route.split("/")[2]), [[]])
            page = int(query.get("continuationToken", "0"))
            more = [("x-ms-continuationtoken", str(page + 1))] if page + 1 < len(pages) else []
            return self._reply({"value": pages[page]}, headers=more)
        if route == "build/builds":
            return self._reply({"value": [
                item for item in world["builds"]
                if item["sourceBranch"] == query["branchName"]
                and str(item["definition"]["id"]) == query["definitions"]
            ]})
        if route.startswith("build/builds/") and route.endswith("/timeline"):
            return self._reply(world["timelines"][int(route.split("/")[2])])
        if route.startswith("build/builds/") and route.endswith("/artifacts"):
            held = world["artifacts"].get(int(route.split("/")[2]), {})
            return self._reply({"value": [{"name": name} for name in held]})
        if route.startswith("build/builds/"):
            run_id = int(route.split("/")[2])
            found = [item for item in world["builds"] if item["id"] == run_id]
            return self._reply(found[0]) if found else self._reply({"message": "gone"}, 404)
        if route == "pipelines/approvals":
            expanded = query.get("$expand") == "steps"
            return self._reply(
                approvals_payload(approval_id=query["approvalIds"]) if expanded else {"value": []}
            )
        if route.endswith("/pullrequestquery"):
            return self._reply({"results": [{MERGE_COMMIT: [{
                "pullRequestId": 42,
                "targetRefName": "refs/heads/main",
                "lastMergeSourceCommit": {"commitId": PR_HEAD_COMMIT},
            }]}]})
        return self._reply({"message": f"unexpected {url.path}"}, 500)

    do_GET = do_POST = _handle


@unittest.skipUnless(shutil.which("powershell"), "needs Windows PowerShell, which the agents run")
class ApprovalScriptsTest(unittest.TestCase):
    """The scripts themselves, against a stand-in for the API."""

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAzureDevOps)
        self.server.world = self.world = {
            "environments": [
                {"id": 7, "name": APPROVAL_ENVIRONMENT},
                {"id": 8, "name": PRODUCTION_ENVIRONMENT},
            ],
            "deployments": {
                7: [[deployment(4711)]],
                8: [
                    [deployment(50, environment=8, finished="2026-11-01T10:00:00Z")],
                    [deployment(60, environment=8, finished="2026-12-01T10:00:00Z")],
                ],
            },
            "builds": [
                build(4712, requested_for="mallory@example.com"),
                build(4711),
                build(50, branch="refs/heads/main", version="1" * 40),
                build(60, branch="refs/heads/main", version=PUBLISHED_COMMIT),
            ],
            "timelines": {4711: timeline(), 4712: timeline(checkpoint=False)},
        }
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.work = Path(holder.name)

    def _run(self, script, **parameters):
        command = [
            "powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(REPO_ROOT / "scripts/approval" / script),
            "-CollectionUri", f"http://127.0.0.1:{self.server.server_port}/org/",
            "-Project", "Architecture",
            "-WorkDir", str(self.work / "api"),
        ]
        for name, value in parameters.items():
            command += [f"-{name}", str(value)]
        environment = {
            **os.environ,
            "SYSTEM_ACCESSTOKEN": "job-token",
            # The scripts call `python`, which on the agent is the job's own.
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        }
        done = subprocess.run(
            command, cwd=REPO_ROOT, env=environment, capture_output=True, text=True, timeout=120
        )
        variables = {}
        for line in done.stdout.splitlines():
            if line.startswith("##vso[task.setvariable variable="):
                name, _, value = line[len("##vso[task.setvariable variable="):].partition("]")
                variables[name] = value
        return done, variables

    def _published(self):
        return self._run(
            "Resolve-PublishedCommit.ps1",
            Environment=PRODUCTION_ENVIRONMENT,
            DefinitionId=DEFINITION,
            Branch="refs/heads/main",
        )

    def _confirm(self, pull_request=42):
        return self._run(
            "Confirm-PullRequestApproval.ps1",
            Environment=APPROVAL_ENVIRONMENT,
            StageName="GovernanceApproval",
            DefinitionId=DEFINITION,
            PullRequestId=pull_request,
            OutputFile=self.work / "confirmed.json",
        )

    def test_the_last_published_commit_is_found_across_pages(self):
        done, variables = self._published()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(variables["publishedCommit"], PUBLISHED_COMMIT)

    def test_nothing_published_yet_is_an_answer_rather_than_a_failure(self):
        self.world["deployments"][8] = [[]]
        done, variables = self._published()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(variables["publishedCommit"], "")

    def test_a_published_run_that_was_deleted_leaves_no_baseline(self):
        """Not the one before it: that would compare with content since replaced."""
        self.world["builds"] = [item for item in self.world["builds"] if item["id"] != 60]
        done, variables = self._published()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(variables["publishedCommit"], "")

    def test_a_publish_made_in_the_meantime_stops_an_unchanged_one(self):
        """Otherwise an older run puts the previous content back, as "unchanged"."""
        for expected, code in ((PUBLISHED_COMMIT, 0), ("1" * 40, 1)):
            with self.subTest(expected=expected):
                done, _ = self._run(
                    "Resolve-PublishedCommit.ps1",
                    Environment=PRODUCTION_ENVIRONMENT,
                    DefinitionId=DEFINITION,
                    Branch="refs/heads/main",
                    ExpectedCommit=expected,
                )
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)

    def _history(self):
        """A repository where `older` was committed before `newer`."""
        repo = self.work / "repo"
        repo.mkdir()

        def git(*arguments):
            return subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
                cwd=repo, check=True, capture_output=True, text=True,
            ).stdout.strip()

        git("init", "-q")
        commits = []
        for name in ("older", "newer"):
            git("commit", "-q", "--allow-empty", "-m", name)
            commits.append(git("rev-parse", "HEAD"))
        return repo, *commits

    def test_an_approved_run_cannot_publish_over_a_newer_one(self):
        """Its approval still holds, so only the order of the commits can stop it."""
        repo, older, newer = self._history()
        for published, publishing, code in (
            (older, newer, 0),  # the ordinary case, also when they merged close together
            (newer, newer, 0),  # publishing the same commit again
            (newer, older, 1),  # an older run, re-run after a newer one published
            ("1" * 40, newer, 0),  # history was rewritten: no order to enforce
        ):
            with self.subTest(published=published[:7], publishing=publishing[:7]):
                self.world["builds"] = [
                    build(60, branch="refs/heads/main", version=published)
                ]
                done, _ = self._run(
                    "Resolve-PublishedCommit.ps1",
                    Environment=PRODUCTION_ENVIRONMENT,
                    DefinitionId=DEFINITION,
                    Branch="refs/heads/main",
                    PublishingCommit=publishing,
                    RepositoryRoot=repo,
                )
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)

    def test_an_approved_first_publish_has_nothing_to_be_older_than(self):
        self.world["deployments"][8] = [[]]
        repo, _, newer = self._history()
        done, _ = self._run(
            "Resolve-PublishedCommit.ps1",
            Environment=PRODUCTION_ENVIRONMENT,
            DefinitionId=DEFINITION,
            Branch="refs/heads/main",
            PublishingCommit=newer,
            RepositoryRoot=repo,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_an_environment_the_build_cannot_see_fails_the_step(self):
        self.world["environments"] = []
        done, variables = self._published()
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("publishedCommit", variables)
        self.assertIn("Reader", done.stdout + done.stderr)

    def test_the_approved_run_is_confirmed_and_named(self):
        done, variables = self._confirm()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(variables["approvedRunId"], "4711")
        confirmed = json.loads((self.work / "confirmed.json").read_text(encoding="utf-8"))
        self.assertTrue(promote(approved_evidence(), confirmed_approval=confirmed).ok)
        self.assertFalse(
            promote(forged("approved", **FORGED_APPROVAL), confirmed_approval=confirmed).ok
        )

    def test_a_pull_request_nobody_approved_fails_the_step(self):
        """A run exists and wrote evidence; it never reached the approval environment."""
        self.world["deployments"][7] = [[]]
        done, variables = self._confirm()
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("approvedRunId", variables)
        self.assertFalse((self.work / "confirmed.json").exists())

    def test_the_approval_is_recorded_on_the_pull_request(self):
        """The existing recording step, which had never been run by a test."""
        request = self.work / "approval_request.json"
        request.write_text(json.dumps(pending_request()), encoding="utf-8")
        output = self.work / "governance_approval.v1.json"
        done, _ = self._run(
            "Get-EnvironmentApproval.ps1",
            BuildId=4711,
            StageName="GovernanceApproval",
            Environment=APPROVAL_ENVIRONMENT,
            RequestFile=request,
            OutputFile=output,
            SourceCommit=PR_HEAD_COMMIT,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        evidence = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(evidence["approver"], "lead.architect@example.com")

    def test_a_merge_commit_is_resolved_to_its_pull_request(self):
        done, variables = self._run(
            "Resolve-ApprovedPullRequest.ps1",
            Provider="azure_repos",
            RepositoryId="repo-id",
            TargetBranch="refs/heads/main",
            MergeCommit=MERGE_COMMIT,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(variables["approvedPullRequestId"], "42")
        self.assertEqual(variables["approvedMergeSourceCommit"], PR_HEAD_COMMIT)


class ChangedPathsScriptTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("powershell") and shutil.which("git"), "needs PowerShell and git")
    def test_a_base_commit_is_compared_directly(self):
        """What changed since the last publish, including what was merged and refused."""
        with tempfile.TemporaryDirectory() as tmp:
            repo, output = Path(tmp) / "repo", Path(tmp) / "changed_paths.txt"
            repo.mkdir()

            def git(*arguments):
                return subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
                    cwd=repo, check=True, capture_output=True, text=True,
                ).stdout.strip()

            def commit(name):
                (repo / name).parent.mkdir(exist_ok=True)
                (repo / name).write_text("x", encoding="utf-8")
                git("add", "-A")
                git("commit", "-q", "-m", name)
                return git("rev-parse", "HEAD")

            git("init", "-q")
            published = commit("README.md")
            commit("standards/api.md")
            head = commit("notes.md")
            done = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 str(REPO_ROOT / "scripts/approval/Get-ChangedPaths.ps1"),
                 "-OutputFile", str(output), "-BaseCommit", published, "-SourceCommit", head],
                cwd=repo, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(
                output.read_text(encoding="utf-8-sig").split(), ["notes.md", "standards/api.md"]
            )


class ReleaseGateWiringTest(unittest.TestCase):
    """The pipeline has to ask both questions, in order, and use the answers."""

    @classmethod
    def setUpClass(cls):
        cls.pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        stages = {stage["stage"]: stage for stage in cls.pipeline["stages"]}
        cls.stages = stages
        cls.validate = stages["Validate"]["jobs"][0]["steps"]
        cls.publish = stages["Publish"]["jobs"][0]["strategy"]["runOnce"]["deploy"]["steps"]

    @staticmethod
    def _names(steps):
        return [step.get("displayName") or step.get("template") or "" for step in steps]

    def _step(self, steps, name):
        return steps[self._names(steps).index(name)]

    def test_validate_finds_the_published_commit_before_it_needs_it(self):
        names = self._names(self.validate)
        lookup = names.index("Find the commit that was last published")
        self.assertLess(lookup, names.index("Collect changed paths"))
        self.assertLess(lookup, names.index("Compute baseline publication fingerprint"))
        step = self.validate[lookup]
        self.assertIn("Resolve-PublishedCommit.ps1", step["powershell"])
        self.assertIn('-Environment "$(productionEnvironment)"', step["powershell"])
        self.assertIn("eq(variables['Build.SourceBranch'], 'refs/heads/main')", step["condition"])
        self.assertEqual(step["env"]["SYSTEM_ACCESSTOKEN"], "$(System.AccessToken)")

    def test_both_comparisons_on_main_are_with_the_published_commit(self):
        paths = self._step(self.validate, "Collect changed paths")["powershell"]
        self.assertIn("-BaseCommit $published", paths)
        baseline = self._step(self.validate, "Compute baseline publication fingerprint")["powershell"]
        self.assertIn("'$(publishedCommit)'", baseline)

    def test_detection_answers_for_main_without_opening_an_approval_there(self):
        script = self._step(self.validate, "Detect publication changes")["powershell"]
        self.assertIn("variable=PublishNeedsApproval;isOutput=true]", script)
        before_detection = script.partition("$cliArgs")[0]
        self.assertIn("ApprovalRequired;isOutput=true]false", before_detection)

    def test_publish_reads_that_answer_and_treats_silence_as_yes(self):
        job = self.stages["Validate"]["jobs"][0]["job"]
        detect = self._step(self.validate, "Detect publication changes")["name"]
        declared = {
            entry["name"]: entry["value"]
            for entry in self.stages["Publish"]["variables"] if "name" in entry
        }
        self.assertEqual(
            declared["publishNeedsApproval"],
            f"$[ stageDependencies.Validate.{job}.outputs['{detect}.PublishNeedsApproval'] ]",
        )
        needed = "ne(variables['publishNeedsApproval'], 'false')"
        for name in (
            "Confirm the approval with Azure DevOps",
            "Download the approval granted on that pull request",
        ):
            with self.subTest(step=name):
                self.assertIn(needed, self._step(self.publish, name)["condition"])
        attest = self._step(self.publish, "Attest that this publish changes nothing")
        self.assertIn("eq(variables['publishNeedsApproval'], 'false')", attest["condition"])

    def test_the_evidence_comes_only_from_the_run_azure_devops_named(self):
        names = self._names(self.publish)
        order = [names.index(name) for name in (
            "Resolve the pull request that produced this commit",
            "Confirm the approval with Azure DevOps",
            "Download the approval granted on that pull request",
            "Enforce the approval this build is publishing under",
            "Publish document bundle to SharePoint",
        )]
        self.assertEqual(order, sorted(order))
        inputs = self._step(self.publish, "Download the approval granted on that pull request")["inputs"]
        self.assertEqual(inputs["buildVersionToDownload"], "specific")
        self.assertEqual(inputs["pipelineId"], "$(approvedRunId)")
        self.assertNotIn("branchName", inputs)

    def test_the_order_of_publishes_is_checked_just_before_the_upload(self):
        names = self._names(self.publish)
        check = names.index("Check that nothing newer has been published")
        self.assertGreater(check, names.index("Enforce the approval this build is publishing under"))
        self.assertEqual(check + 1, names.index("Publish document bundle to SharePoint"))
        step = self.publish[check]
        self.assertNotIn("condition", step)
        self.assertIn("ExpectedCommit = '$(comparedWithCommit)'", step["powershell"])
        self.assertIn('PublishingCommit = "$(Build.SourceVersion)"', step["powershell"])
        own = next(step for step in self.publish if step.get("checkout") == "self")
        self.assertEqual(own["fetchDepth"], 0, "the order needs the whole history")
        lookup = self._step(self.validate, "Find the commit that was last published")["name"]
        declared = {
            entry["name"]: entry["value"]
            for entry in self.stages["Publish"]["variables"] if "name" in entry
        }
        self.assertEqual(
            declared["comparedWithCommit"],
            "$[ stageDependencies.Validate.GovernanceApprovalGate.outputs"
            f"['{lookup}.publishedCommit'] ]",
        )

    def test_the_gate_and_the_register_are_given_both_answers(self):
        gate = self._step(self.publish, "Enforce the approval this build is publishing under")
        template = yaml.safe_load(
            (REPO_ROOT / "azure-pipelines/templates/record-publication.yml").read_text(encoding="utf-8")
        )
        record = self._step(template["steps"], "Record this publication in the register")
        for label, script in (("gate", gate["powershell"]), ("register", record["powershell"])):
            for argument in ("--approval-required", "--confirmed-approval"):
                with self.subTest(step=label, argument=argument):
                    self.assertIn(argument, script)
        parameters = self._step(self.publish, "templates/record-publication.yml")["parameters"]
        self.assertEqual(parameters["approvalRequired"], "$(publishNeedsApproval)")
        self.assertEqual(parameters["confirmedApprovalFile"], "$(confirmedApprovalFile)")

    def test_only_the_approval_stage_publishes_approval_evidence(self):
        """A pull request cannot attest that it needs no approval. Nothing would trust it."""
        publishers = []
        for name, stage in self.stages.items():
            job = stage["jobs"][0]
            steps = job.get("steps") or job["strategy"]["runOnce"]["deploy"]["steps"]
            publishers += [
                name for step in steps
                if (step.get("inputs") or {}).get("artifact") == "governance-approval"
            ]
        self.assertEqual(publishers, ["GovernanceApproval"])
        self.assertNotIn("attest-no-approval", str(self.validate))


@unittest.skipUnless(shutil.which("powershell") and shutil.which("git"), "needs PowerShell and git")
class ValidateStepsRunTest(unittest.TestCase):
    """Two inline steps of the pipeline, run the way the agent runs them.

    Windows PowerShell with `$ErrorActionPreference = "stop"`, which is the
    task's default and turns a redirected line on stderr into a failure. Reading
    the YAML does not show that.
    """

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.repo = self.root / "governance"
        origin = self.root / "origin"
        origin.mkdir()
        self._git("init", "-q", "-b", "main", at=origin)
        self.published = self._commit(origin, "standards/api.md")
        self._git("clone", "-q", str(origin), str(self.repo), at=self.root)
        self._git("checkout", "-q", "-b", "change", at=self.repo)
        self.head = self._commit(self.repo, "pipelines/azure-pipelines.yml")
        # The target branch moves on, as it does while a pull request is open.
        self._commit(origin, "README.md")

    @staticmethod
    def _git(*arguments, at):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
            cwd=at, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def _commit(self, repo, name):
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text(name, encoding="utf-8")
        self._git("add", "-A", at=repo)
        self._git("commit", "-q", "-m", name, at=repo)
        return self._git("rev-parse", "HEAD", at=repo)

    def _run(self, display_name, **variables):
        values = {
            "toolchainRoot": REPO_ROOT,
            "governanceRoot": self.repo,
            "changedPathsFile": self.root / "changed_paths.txt",
            "baselineWorktree": self.root / "baseline",
            "baseFingerprintFile": self.root / "base.json",
            "Agent.TempDirectory": self.root,
            "Build.SourceVersion": self.head,
            **variables,
        }
        pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        step = next(
            step for step in pipeline["stages"][0]["jobs"][0]["steps"]
            if step.get("displayName") == display_name
        )
        body = step["powershell"]
        for name, value in values.items():
            body = body.replace(f"$({name})", str(value))
        script = self.root / "step.ps1"
        script.write_text("$ErrorActionPreference = 'stop'\n" + body, encoding="utf-8")
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", f". '{script}'; exit $LASTEXITCODE"],
            cwd={"$(toolchainRoot)": REPO_ROOT, "$(governanceRoot)": self.repo}[
                step["workingDirectory"]
            ],
            capture_output=True, text=True, timeout=120,
        )

    def _changed_paths(self):
        return (self.root / "changed_paths.txt").read_text(encoding="utf-8-sig").split()

    PULL_REQUEST = {
        "Build.Reason": "PullRequest",
        "Build.SourceBranch": "refs/pull/42/merge",
        "System.PullRequest.TargetBranch": "refs/heads/main",
    }
    MAIN = {"Build.Reason": "IndividualCI", "Build.SourceBranch": "refs/heads/main"}

    def test_a_pull_request_lists_what_it_changed(self):
        done = self._run("Collect changed paths", **self.PULL_REQUEST)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self._changed_paths(), ["pipelines/azure-pipelines.yml"])

    def test_a_file_moved_out_of_a_governed_folder_is_still_listed_there(self):
        self._git("mv", "standards/api.md", "api.md", at=self.repo)
        self._git("commit", "-q", "-m", "move", at=self.repo)
        head = self._git("rev-parse", "HEAD", at=self.repo)
        done = self._run(
            "Collect changed paths", **{**self.PULL_REQUEST, "Build.SourceVersion": head}
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("standards/api.md", self._changed_paths())

    def test_a_governed_file_with_an_accented_name_keeps_its_folder(self):
        """git quotes such a path by default, so it would start with a quote mark."""
        head = self._commit(self.repo, "standards/caf\u00e9.md")
        done = self._run(
            "Collect changed paths", **{**self.PULL_REQUEST, "Build.SourceVersion": head}
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(
            len([path for path in self._changed_paths() if path.startswith("standards/")]), 1
        )

    def test_a_commit_message_cannot_give_the_agent_a_command(self):
        """The agent obeys `##vso[...]` anywhere in a line of a step's output."""
        self._git(
            "commit", "-q", "--allow-empty", "-m", "##vso[task.prependpath]C:\\evil", at=self.repo
        )
        done = self._run(
            "Compute baseline publication fingerprint",
            publishedCommit=self._git("rev-parse", "HEAD", at=self.repo), **self.MAIN,
        )
        self.assertNotIn("task.prependpath", done.stdout + done.stderr)

    def test_main_lists_what_changed_since_the_last_publish(self):
        done = self._run("Collect changed paths", publishedCommit=self.published, **self.MAIN)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self._changed_paths(), ["pipelines/azure-pipelines.yml"])

    def test_main_with_nothing_to_compare_with_lists_nothing(self):
        for label, commit in {
            "never published": "",
            "variable never set": "$(publishedCommit)",
            "history rewritten": "0123456789" * 4,
        }.items():
            with self.subTest(label):
                done = self._run("Collect changed paths", publishedCommit=commit, **self.MAIN)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(self._changed_paths(), [])

    def test_a_baseline_that_cannot_be_checked_out_is_reported_and_passes(self):
        """Anticipated, so it must not cost the run its result."""
        done = self._run(
            "Compute baseline publication fingerprint",
            publishedCommit="0123456789" * 4, **self.MAIN,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("GOVERNANCE NOTE", done.stdout)
        self.assertFalse((self.root / "base.json").exists())


class StepsAreConfinedTest(unittest.TestCase):
    """Text from the governance repository cannot steer the run that prints it.

    Commit messages, file names and document text all reach the log, and the
    agent obeys `##vso[...]` commands it finds there. One that prepends a folder
    to PATH replaces `python` for every later step. So each step says which
    variables it sets, PATH counts as one, and the agent refuses the rest.
    """

    # What a step may still do when `commands: restricted`. Anything else it
    # asks for, such as a run summary, needs the full set.
    RESTRICTED_ALLOWS = {"task.setvariable", "task.logissue"}

    @classmethod
    def setUpClass(cls):
        cls.scripts = {path.name: path for path in REPO_ROOT.glob("scripts/**/*.ps1")}
        pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        cls.steps = []
        templates = set()
        for stage in pipeline["stages"]:
            job = stage["jobs"][0]
            for step in job.get("steps") or job["strategy"]["runOnce"]["deploy"]["steps"]:
                if "template" in step:
                    templates.add(step["template"])
                elif "powershell" in step:
                    cls.steps.append((f"{stage['stage']}: {step['displayName']}", step))
        for template in sorted(templates):
            parsed = yaml.safe_load((PIPELINE_PATH.parent / template).read_text(encoding="utf-8"))
            cls.steps += [
                (f"{template}: {step['displayName']}", step)
                for step in parsed["steps"] if "powershell" in step
            ]

    def _commands(self, step):
        """The agent commands a step issues, its scripts included."""
        text, pending, seen = step["powershell"], [step["powershell"]], set()
        while pending:
            for name in re.findall(r"([A-Za-z][\w.-]*\.ps1)", pending.pop()):
                if name in self.scripts and name not in seen:
                    seen.add(name)
                    body = self.scripts[name].read_text(encoding="utf-8")
                    text += body
                    pending.append(body)
        text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        return (
            set(re.findall(r"##vso\[([\w.]+)", text)),
            set(re.findall(r"##vso\[task\.setvariable variable=(\w+)", text)),
        )

    def test_every_step_names_exactly_the_variables_it_sets(self):
        self.assertGreater(len(self.steps), 25)
        for label, step in self.steps:
            _, variables = self._commands(step)
            with self.subTest(step=label):
                allowed = (step.get("target") or {}).get("settableVariables")
                self.assertEqual(
                    allowed, sorted(variables) if variables else "none",
                    "declare target.settableVariables for this step",
                )

    def test_a_step_that_needs_no_other_agent_service_gets_none(self):
        for label, step in self.steps:
            commands, _ = self._commands(step)
            with self.subTest(step=label):
                expected = "restricted" if commands <= self.RESTRICTED_ALLOWS else None
                self.assertEqual((step.get("target") or {}).get("commands"), expected)

    def test_a_checkout_cannot_set_a_variable_either(self):
        """It prints the title of the commit it checked out."""
        pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        for stage in pipeline["stages"]:
            job = stage["jobs"][0]
            steps = job.get("steps") or job["strategy"]["runOnce"]["deploy"]["steps"]
            checkouts = [step for step in steps if "checkout" in step]
            self.assertEqual(len(checkouts), 2)
            for step in checkouts:
                with self.subTest(stage=stage["stage"], checkout=step["checkout"]):
                    self.assertEqual(step["target"], {"settableVariables": "none"})

    def test_python_never_starts_in_the_governance_repository(self):
        """`python -m` looks for modules in the current folder first, so a file
        there would run in place of this toolchain."""
        for label, step in self.steps:
            if not re.search(r"\bpython\b", step["powershell"]):
                continue
            with self.subTest(step=label):
                self.assertEqual(step.get("workingDirectory"), "$(toolchainRoot)")
                self.assertNotRegex(step["powershell"], r"Push-Location|Set-Location|\bcd ")

    def test_detection_does_not_print_the_paths_it_read(self):
        """It may set the two answers, so a file name must not be able to."""
        detect = next(step for label, step in self.steps if label.endswith("Detect publication changes"))
        self.assertRegex(detect["powershell"], r"python \$cliArgs \| Out-Null")


class ReRunTest(unittest.TestCase):
    """What a second attempt, or a refusal, leaves behind."""

    @classmethod
    def setUpClass(cls):
        pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        cls.publish = pipeline["stages"][2]["jobs"][0]["strategy"]["runOnce"]["deploy"]["steps"]
        cls.record = yaml.safe_load(
            (PIPELINE_PATH.parent / "templates/record-publication.yml").read_text(encoding="utf-8")
        )["steps"]

    def test_a_second_attempt_does_not_reuse_an_artifact_name(self):
        """A run keeps the first attempt's artifacts. A clash would fail the job
        after the upload, so the publish would never be recorded as one."""
        names = [
            step["inputs"]["artifact"] for step in (*self.publish, *self.record)
            if str(step.get("task", "")).startswith("PublishPipelineArtifact")
        ]
        self.assertEqual(len(names), 3)
        for name in names:
            with self.subTest(artifact=name):
                self.assertTrue(name.endswith("-$(System.StageAttempt)-$(System.JobAttempt)"))

    @unittest.skipUnless(shutil.which("powershell"), "needs PowerShell")
    def test_a_direct_push_is_recorded_as_an_attempt(self):
        """No pull request was found, so the variables naming one were never set."""
        step = next(
            step for step in self.record
            if step["displayName"] == "Record this publication in the register"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "head.json").write_text(json.dumps({
                "content_sha256": "1" * 64, "presentation_sha256": "2" * 64,
                "render_sha256": "3" * 64, "combined_sha256": APPROVED_FINGERPRINT,
            }), encoding="utf-8")
            (root / "prior").mkdir()
            (root / "prior/production_runs.json").write_text('{"runs": []}', encoding="utf-8")
            body = step["powershell"]
            for name, value in {
                "registerDir": root / "register",
                "priorRegisterDir": root / "prior",
                "fingerprintFile": root / "head.json",
                "pullRequestId": "$(approvedPullRequestId)",
                "mergeSourceCommit": "$(approvedMergeSourceCommit)",
                "approvalRequired": "true",
            }.items():
                body = body.replace("${{ parameters.%s }}" % name, str(value))
            body = re.sub(r"\$\{\{ parameters\.(\w+) \}\}", lambda m: str(root / m.group(1)), body)
            body = re.sub(r"\$\((Build\.[\w.]+)\)", "x", body)
            script = root / "record.ps1"
            script.write_text("$ErrorActionPreference = 'stop'\n" + body, encoding="utf-8")
            environment = {
                **os.environ,
                "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
            }
            done = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-Command", f". '{script}'; exit $LASTEXITCODE"],
                cwd=REPO_ROOT, env=environment, capture_output=True, text=True, timeout=60,
            )
            self.assertNotEqual(done.returncode, 0)
            attempts = list((root / "register/attempts").glob("*.json"))
            self.assertEqual(len(attempts), 1, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
