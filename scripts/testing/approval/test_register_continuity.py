"""Every publish continues the register the one before it left behind.

The register is a chain, and each publish appends to the copy an earlier run
kept as an artifact. Taking that copy from the newest run of `main` is wrong: a
run that failed in `Validate` is a run of `main` too, and it holds no register.
The publish after it then started a new chain at record 1, which verifies.

These tests run the steps of `record-publication.yml` in order, the way the agent
does: each condition is evaluated, each PowerShell step runs in Windows
PowerShell, and the REST calls reach the local stand-in. Only the two artifact
tasks are emulated. `_download` follows the task's source
(`PipelineArtifactPluginV2.cs` in microsoft/azure-pipelines-agent): "latest" is
the newest finished run of the branch with an accepted result, whatever it holds,
and a pattern that matches nothing downloads nothing and succeeds.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from fnmatch import fnmatch
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

from docs_studio_publish.fingerprint import write_publication_fingerprint
from docs_studio_publish.register import RegisterStore

from .test_publication_register import (
    MERGE_COMMIT,
    PR_HEAD_COMMIT,
    RECORD_TEMPLATE_PATH,
    REPO_ROOT,
    approved_evidence,
    confirmed_approval,
    fingerprint,
    model,
    publish_evidence,
    record,
)
from .test_release_gate import (
    DEFINITION,
    PRODUCTION_ENVIRONMENT,
    FakeAzureDevOps,
    build,
    deployment,
)

MAIN = "refs/heads/main"
PRODUCTION = 8
RESULT_INPUTS = {
    "partiallySucceeded": "allowPartiallySucceededBuilds",
    "failed": "allowFailedBuilds",
    "canceled": "allowCanceledBuilds",
}


FIND = "Find the register as it stood before this publish"
DOWNLOAD = "Download the register as it stood before this publish"
SEED = "Seed the register from the previous publish"
RECORD = "Record this publication in the register"
REPORT = "Report what the register does not hold"


class StepFailed(Exception):
    pass


def finished_at(run_id):
    """Runs finish in the order of their numbers, one a day."""
    return f"2026-11-{min(run_id, 30):02d}T10:00:00Z"


@unittest.skipUnless(shutil.which("powershell"), "needs Windows PowerShell, which the agents run")
class RegisterContinuityTest(unittest.TestCase):
    """One publish by run 100, after whatever the test says happened before it."""

    RUN = 100
    # Whether `$(name)` disappears when the variable was set to nothing.
    empties_expand = True

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.register = self.root / "register"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAzureDevOps)
        self.server.world = self.world = {
            "environments": [{"id": PRODUCTION, "name": PRODUCTION_ENVIRONMENT}],
            "deployments": {PRODUCTION: [[]]},
            "builds": [build(self.RUN, branch=MAIN, status="inProgress", result=None)],
            "artifacts": {},
        }
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

        write_publication_fingerprint(fingerprint(), self.root / "head.json")
        for name, payload in {
            "approval.json": approved_evidence(),
            "confirmed.json": confirmed_approval(),
            "model.json": model(),
            "publish.json": publish_evidence(),
            "config.json": {},
        }.items():
            (self.root / name).write_text(json.dumps(payload), encoding="utf-8")

    # -- what happened before -------------------------------------------------

    def _ran(self, run_id, *, result="succeeded", deployed=None, branch=MAIN):
        """An earlier run. `deployed` is the result of its Publish stage, and None
        when it never got that far."""
        finished = finished_at(run_id)
        self.world["builds"].append(
            {**build(run_id, branch=branch, result=result), "finishTime": finished}
        )
        if deployed:
            self.world["deployments"][PRODUCTION][0].append(
                deployment(run_id, environment=PRODUCTION, finished=finished, result=deployed)
            )

    def _left_a_register(self, run_id, *, recorded, attempt="1-1"):
        """The artifact a run kept, holding one record for each run in `recorded`."""
        folder = self.root / "artifacts" / f"{run_id}-{attempt}"
        store = RegisterStore(folder)
        for source in recorded:
            store.append(record(
                position=store.next_position(), run_id=str(source),
                published_at=finished_at(len(store.records()) + 1),
            ))
        store.write_indexes()
        self.world["artifacts"].setdefault(run_id, {})[f"publication-register-{attempt}"] = folder
        return folder

    def _published(self, run_id, *, recorded, deployed="succeeded", result="succeeded"):
        self._ran(run_id, result=result, deployed=deployed)
        return self._left_a_register(run_id, recorded=recorded)

    # -- the template, run ----------------------------------------------------

    def _publish_again(self, *, finished=29):
        """Re-run the job: a new agent, and the attempt before it in the history."""
        for folder in (self.register, self.root / "prior", self.root / "agent"):
            shutil.rmtree(folder, ignore_errors=True)
        self.world["deployments"][PRODUCTION][0].append(deployment(
            self.RUN, environment=PRODUCTION, finished=finished_at(finished), result="failed"
        ))
        return self._publish(attempt=2)

    def _publish(self, *, attempt=1, approved=True):
        """Run the template's steps, and return the ones that failed the job.

        `flagged` gets the ones that failed without failing it: the run then ends
        as succeeded with issues.
        """
        steps = yaml.safe_load(RECORD_TEMPLATE_PATH.read_text(encoding="utf-8"))["steps"]
        # All but the archive copy, which adds nothing here and takes a while.
        steps = [step for step in steps if "archive" not in step["displayName"]]
        if not approved:
            (self.root / "approval.json").unlink()
        self.variables = {
            "System.StageAttempt": str(attempt),
            "System.JobAttempt": "1",
            "System.TeamFoundationCollectionUri": f"http://127.0.0.1:{self.server.server_port}/org/",
            "System.TeamProject": "Architecture",
            "System.TeamProjectId": "Architecture",
            "System.DefinitionId": str(DEFINITION),
            "System.AccessToken": "job-token",
            "Agent.TempDirectory": str(self.root / "agent"),
            "Build.BuildId": str(self.RUN),
            "Build.SourceBranch": MAIN,
            "Build.SourceVersion": MERGE_COMMIT,
            "Build.Repository.Name": "governance",
            "productionEnvironment": PRODUCTION_ENVIRONMENT,
            "toolchainRoot": str(REPO_ROOT),
        }
        self.parameters = {
            "registerDir": self.register,
            "priorRegisterDir": self.root / "prior",
            "configPath": self.root / "config.json",
            "modelPath": self.root / "model.json",
            "fingerprintFile": self.root / "head.json",
            "approvalEvidenceFile": self.root / "approval.json",
            "approvalRequired": "true",
            "confirmedApprovalFile": self.root / "confirmed.json",
            "publishEvidenceFile": self.root / "publish.json",
            "pullRequestId": "42",
            "mergeSourceCommit": PR_HEAD_COMMIT,
            "runUrl": "https://dev.azure.com/example/run",
            "requireArchive": "false",
        }
        failed, self.flagged, self.log = [], [], ""
        for step in steps:
            if not self._runs(step.get("condition", "succeeded()"), failed):
                continue
            try:
                if "powershell" in step:
                    self._powershell(step)
                elif step["task"].startswith("DownloadPipelineArtifact"):
                    self._download(step)
                else:
                    self._keep(step)
            except StepFailed:
                (self.flagged if step.get("continueOnError") else failed).append(step["displayName"])
        return failed

    def _expand(self, text):
        """Parameters, then the variables that exist. One never set stays as text."""
        text = re.sub(
            r"\$\{\{ parameters\.(\w+) \}\}", lambda m: str(self.parameters[m.group(1)]), str(text)
        )
        def value(match):
            found = self.variables.get(match.group(1))
            if found is None or (found == "" and not self.empties_expand):
                return match.group(0)
            return found

        return re.sub(r"\$\(([\w.]+)\)", value, text)

    def _runs(self, condition, failed):
        expression = re.sub(r"variables\['([^']+)'\]", r"value('\1')", condition)
        expression = re.sub(r"\b(and|or)\(", r"\1_(", expression)
        return eval(expression, {"__builtins__": {}}, {
            "always": lambda: True,
            "succeeded": lambda: not failed,
            "value": lambda name: self.variables.get(name, ""),
            "and_": lambda *terms: all(terms),
            "or_": lambda *terms: any(terms),
            "eq": lambda left, right: left == str(right),
            "ne": lambda left, right: left != str(right),
            "gt": lambda left, right: left > str(right),
        })

    def _powershell(self, step):
        script = self.root / "step.ps1"
        script.write_text(
            "$ErrorActionPreference = 'stop'\n" + self._expand(step["powershell"]), encoding="utf-8"
        )
        environment = {
            **os.environ,
            **{name: self._expand(value) for name, value in (step.get("env") or {}).items()},
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        }
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", f". '{script}'; exit $LASTEXITCODE"],
            cwd=REPO_ROOT, env=environment, capture_output=True, text=True, timeout=120,
        )
        self.log += done.stdout + done.stderr
        for line in done.stdout.splitlines():
            match = re.match(r"##vso\[task\.setvariable variable=(\w+)\](.*)", line)
            if match:
                self.variables[match.group(1)] = match.group(2)
        if done.returncode:
            raise StepFailed(step["displayName"])

    def _download(self, step):
        inputs = {name: self._expand(value) for name, value in step["inputs"].items()}
        if inputs["buildType"] == "current":
            run_id = self.RUN
        elif inputs["buildVersionToDownload"] == "specific":
            if not inputs["pipelineId"].isdigit():
                raise StepFailed("RunIDNotValid")
            run_id = int(inputs["pipelineId"])
        else:
            accepted = {"succeeded"} | {
                result for result, name in RESULT_INPUTS.items()
                if inputs.get(name, "").lower() == "true"
            }
            finished = [
                item for item in self.world["builds"]
                if item["status"] == "completed" and item["result"] in accepted
                and item["sourceBranch"] == inputs["branchName"]
            ]
            if not finished:
                raise StepFailed("BuildsDoesNotExist")
            run_id = max(finished, key=lambda item: item["finishTime"])["id"]
        if run_id in self.world.get("undownloadable", ()):
            raise StepFailed("the download broke off")
        held = self.world["artifacts"].get(run_id, {})
        if inputs.get("artifactName"):
            # One artifact by name arrives without a folder of its own.
            if inputs["artifactName"] not in held:
                raise StepFailed("there is no such artifact")
            shutil.copytree(held[inputs["artifactName"]], inputs["targetPath"], dirs_exist_ok=True)
            return
        name_pattern = inputs["itemPattern"].partition("/")[0]
        for name, folder in held.items():
            if fnmatch(name, name_pattern):
                shutil.copytree(folder, Path(inputs["targetPath"]) / name, dirs_exist_ok=True)

    def _keep(self, step):
        inputs = {name: self._expand(value) for name, value in step["inputs"].items()}
        folder = self.root / "artifacts" / f"{self.RUN}-{inputs['artifact']}"
        shutil.copytree(inputs["targetPath"], folder)
        self.world["artifacts"].setdefault(self.RUN, {})[inputs["artifact"]] = folder

    # -- what it left behind --------------------------------------------------

    def _records(self):
        return RegisterStore(self.register).records()

    def _recorded_runs(self):
        return [item["source"]["run_id"] for item in self._records()]

    def _named(self):
        """What the newest record says is missing."""
        missing = self._records()[-1]["chain"].get("missing_runs", [])
        return [(run["run_id"], run["published"]) for run in missing]

    def _kept(self):
        """The register artifacts this run leaves for the next one."""
        return sorted(self.world["artifacts"].get(self.RUN, {}))

    # -- the tests ------------------------------------------------------------

    def test_a_run_that_failed_before_publishing_does_not_restart_the_chain(self):
        """The fault this file is about: the newest run of main holds no register."""
        self._published(10, recorded=[5, 10])
        self._ran(11, result="failed")
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["5", "10", "100"], self.log)
        self.assertEqual(self._records()[-1]["chain"]["state"], "linked")
        self.assertEqual(self.flagged, [])

    def test_the_first_publish_opens_the_chain_and_asks_for_a_look(self):
        """Nothing here can tell a first publish from a history Azure DevOps no
        longer has, after the environment was created again, say. A person can."""
        self._ran(11, result="failed")
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["100"])
        self.assertEqual(self._records()[0]["chain"]["state"], "genesis")
        self.assertEqual(self.flagged, [REPORT])
        self.assertRegex(self.log, r"##vso\[task\.logissue type=warning\].*record 1")

    def _hands_its_register_on(self, result):
        self._published(10, recorded=[10])
        self._published(11, recorded=[10, 11], deployed=result, result=result)
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "11", "100"])
        self.assertEqual(self.flagged, [])

    def test_a_publish_that_failed_after_it_was_recorded_is_continued(self):
        """The archive copy failed, say. Not a success, and the record is real."""
        self._hands_its_register_on("failed")

    def test_a_publish_that_was_cancelled_after_it_was_recorded_is_continued(self):
        self._hands_its_register_on("canceled")

    def test_a_deployment_that_left_no_register_is_passed_over_and_named(self):
        self._published(10, recorded=[10])
        self._ran(11, result="failed", deployed="failed")
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "100"])
        self.assertEqual(self._named(), [("11", False)])
        self.assertEqual(self.flagged, [REPORT])

    def test_a_register_from_a_run_of_another_branch_is_not_continued(self):
        """A pull request can publish any artifact under this name. Failed
        deployments count here, so reaching the history is not proof enough."""
        self._published(10, recorded=[10])
        self._ran(11, result="failed", deployed="failed", branch="refs/pull/42/merge")
        self._left_a_register(11, recorded=[11])
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "100"])

    def test_a_restart_is_reported_once_and_does_not_fail_the_deployment(self):
        """The earlier run was deleted, and its register with it.

        The content is live and recorded. A failed deployment would leave an older
        one counting as the last published, and let older content go out over it.
        """
        self._ran(10, deployed="succeeded")
        self.world["builds"] = [item for item in self.world["builds"] if item["id"] != 10]
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._records()[0]["chain"]["state"], "unlinked")
        self.assertEqual(self._named(), [("10", True)])
        self.assertEqual(self.flagged, [REPORT])
        self.assertIn("##vso[task.logissue type=error]", self.log)

        self.assertEqual(self._publish_again(), [], self.log)
        self.assertEqual([item["sequence"] for item in self._records()], [1, 2])
        self.assertEqual(self.flagged, [])

    def test_a_publish_missing_from_the_middle_is_named(self):
        self._published(10, recorded=[10])
        self._ran(11, deployed="succeeded")
        self.assertEqual(self._publish(), [], self.log)
        newest = self._records()[-1]
        self.assertEqual((newest["sequence"], newest["chain"]["state"]), (2, "linked"))
        self.assertEqual(self._named(), [("11", True)])

    def test_a_record_lost_to_an_overlap_is_named(self):
        """Both continued run 10, and only one of them can be continued. Run 11's
        job failed after it had published and recorded."""
        self._published(10, recorded=[10])
        self._published(11, recorded=[10, 11], deployed="failed", result="failed")
        self._published(12, recorded=[10, 12])
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "12", "100"])
        self.assertEqual(self._named(), [("11", False)])

    def test_running_again_after_an_overlap_leaves_one_chain(self):
        """This run and run 11 both wrote record 2. Merged, they never verify again."""
        self._published(10, recorded=[10])
        self._published(11, recorded=[10, 11])
        self._left_a_register(self.RUN, recorded=[10, self.RUN])
        self.assertEqual(self._publish_again(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "100", "100"])
        self.assertEqual(self._named(), [("11", True)])

    def test_running_again_continues_whoever_published_last(self):
        self._published(10, recorded=[10])
        self._left_a_register(self.RUN, recorded=[10, self.RUN])
        self._published(29, recorded=[10, self.RUN, 29])
        self.assertEqual(self._publish_again(finished=28), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "100", "29", "100"])
        self.assertEqual(self.flagged, [])

    def test_the_newest_attempt_of_a_run_is_the_one_continued(self):
        """Attempt 10 ran after attempt 2, and holds what attempt 2 wrote."""
        self._ran(10, deployed="succeeded")
        self._left_a_register(10, recorded=[10], attempt="1-10")
        self._left_a_register(10, recorded=[9], attempt="1-2")
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["10", "100"])

    def test_a_refused_publish_does_not_hide_the_history_from_the_next(self):
        self._published(10, recorded=[5, 10])
        self._ran(11, result="failed")
        self.assertEqual(self._publish(approved=False), [RECORD], self.log)
        kept = RegisterStore(self.world["artifacts"][self.RUN]["publication-register-1-1"])
        self.assertEqual((len(kept.records()), len(kept.attempts())), (2, 1))

    def _records_nothing(self, *failed):
        """Recording would start a second chain, and the next publish would
        continue that one. With no register from this run, it continues the last."""
        self.assertEqual(self._publish(), list(failed), self.log)
        self.assertEqual(self._kept(), [])
        self.assertIn("has not been recorded", self.log)

    def test_nothing_is_recorded_when_the_history_cannot_be_read(self):
        self._published(10, recorded=[10])
        self.world["environments"] = []
        self._records_nothing(FIND, SEED)

    def test_nothing_is_recorded_when_the_register_does_not_arrive(self):
        self._published(10, recorded=[10])
        self.world["undownloadable"] = {10}
        self._records_nothing(DOWNLOAD, SEED)

    def test_nothing_is_recorded_when_the_download_broke_off_part_way(self):
        """Files are left behind, and the steps after it run whatever happened."""
        folder = self._published(10, recorded=[5, 10])
        record_file = next(folder.glob("records/00002-*.json"))
        record_file.write_bytes(record_file.read_bytes()[:400])
        self._records_nothing(SEED)

    def test_a_variable_set_to_nothing_is_not_read_as_a_run(self):
        self.empties_expand = False
        self._ran(11, result="failed")
        self.assertEqual(self._publish(), [], self.log)
        self.assertEqual(self._recorded_runs(), ["100"])


if __name__ == "__main__":
    unittest.main()
