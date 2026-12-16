"""The Validate stage must finish Succeeded, never SucceededWithIssues.

Why this is a control and not tidiness
--------------------------------------
On a pull request, the Validate stage's run is the only carrier of the governance
approval to the build that publishes. The Publish stage downloads that run's
`governance-approval` artifact with `allowPartiallySucceededBuilds: false`, and
`refs/pull/N/merge` is not rebuilt after the merge -- so a run that finishes
PartiallySucceeded produces an approval that can be granted and can never be
spent, with no recovery.

Azure DevOps sets a task to SucceededWithIssues, and therefore the run to
PartiallySucceeded, in exactly two ways that this repository controls:

  * `##vso[task.logissue type=warning]`
  * a `continueOnError: true` task that fails

Four of those existed at once, and three of them fired in states the design
treats as normal: no Teams flow configured (declared not required in
`examples/approval_config.sample.json`), no retention-lease permission (a one-time
grant most projects do not have on day one), and a baseline build that failed
(anticipated -- the step retries it). The fourth was the notification post itself.
So the ordinary first pull request of a series went orange, correctly required
approval, was approved, merged, and then could not publish.

The fix removed the warnings rather than relaxing the download, because
`allowPartiallySucceededBuilds: false` has a job to do: reject a run where
something genuinely unexpected happened. Both halves of that coupling are
asserted here together, because the coupling is what is invisible in review --
a warning added to a template three files away is a perfectly reasonable-looking
diff, and it breaks publishing.

What this file enforces
-----------------------
The class, not the four instances. It walks the Validate stage's whole path --
the stage's inline step bodies, the templates those steps use, and the PowerShell
scripts they invoke -- and fails on any warning marker or `continueOnError` it
finds. A new one is not a test edit away from passing: it has to be added to
`ACKNOWLEDGED_ISSUE_SOURCES` with a reason, which is a diff a reviewer will see
and ask about.

Suppression is not silence. Each condition that no longer warns still prints a
`GOVERNANCE NOTE:` line and attaches a section to the run summary through
`##vso[task.uploadsummary]`, which is visible on the build page and sets no task
result. That is asserted too, because informational output nobody sees would be a
regression in the other direction.
"""

import re
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
PIPELINE_PATH = REPO_ROOT / "azure-pipelines/governance-approval.yml"
PIPELINE_DIR = PIPELINE_PATH.parent
CLI_PATH = REPO_ROOT / "docs_studio_publish/cli.py"

# The literal emissions, not the words. A comment explaining why a warning is
# forbidden must not read as a warning, so comments are stripped before matching
# and the marker includes its `##vso[` prefix.
WARNING_MARKERS = (
    "##vso[task.logissue type=warning",
    "##vso[task.complete result=SucceededWithIssues",
)

# Deliberate exceptions, as "unit label" -> why this one cannot cost the run its
# approval. Empty on purpose: there is no condition on this path today that is
# worth a task warning. Adding an entry is the acknowledgement, and it belongs in
# the same commit as the warning it excuses.
ACKNOWLEDGED_ISSUE_SOURCES: dict = {}

# Emitting a note instead of a warning is only acceptable while the note is
# somewhere an operator looks.
VISIBLE_NOTE_MARKERS = ("GOVERNANCE NOTE:", "##vso[task.uploadsummary]")

NOTE_EMITTING_FILES = (
    "azure-pipelines/templates/require-variables.yml",
    "azure-pipelines/templates/retain-run.yml",
    "scripts/approval/Send-ApprovalNotification.ps1",
)


def _repo_scripts() -> dict:
    """Every PowerShell script in the repository, by file name."""
    return {path.name: path for path in sorted(REPO_ROOT.glob("scripts/**/*.ps1"))}


def _without_comments(text: str, *, powershell: bool) -> str:
    """The executable text only.

    A `#`-leading line is a comment in both YAML and PowerShell, which is the
    same syntax either way, so one rule covers a template, an inline step body
    and a script. `<# ... #>` block comments are PowerShell only.
    """
    if powershell:
        text = re.sub(r"<#.*?#>", "", text, flags=re.DOTALL)
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def _step_body(step: dict) -> str:
    for key in ("powershell", "pwsh", "script", "bash"):
        body = step.get(key)
        if isinstance(body, str):
            return body
    return ""


def _step_label(step: dict) -> str:
    return step.get("displayName") or step.get("template") or step.get("task") or "unnamed step"


def _validate_steps() -> list:
    pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
    stage = next(entry for entry in pipeline["stages"] if entry["stage"] == "Validate")
    return stage["jobs"][0]["steps"]


def _script_names(body: str) -> set:
    return set(re.findall(r"([A-Za-z][\w.-]*\.ps1)", body))


def validate_path() -> dict:
    """Every unit of text that runs on the Validate stage's path.

    Keys are labels a failure message can name. Values are
    `(text, is_powershell)`. Templates are included whole rather than
    step-by-step: their headers are comments and are stripped, and a warning
    emitted from anywhere in one still lands on this stage.
    """
    scripts = _repo_scripts()
    units: dict = {}
    referenced: set = set()

    for step in _validate_steps():
        body = _step_body(step)
        if body:
            units[f"governance-approval.yml :: {_step_label(step)}"] = (body, True)
            referenced |= _script_names(body)
        template = step.get("template")
        if template:
            path = PIPELINE_DIR / template
            text = path.read_text(encoding="utf-8")
            units[f"azure-pipelines/{template}"] = (text, False)
            referenced |= _script_names(text)

    # A script can dot-source another, so follow the names to the end.
    pending = sorted(referenced)
    while pending:
        path = scripts.get(pending.pop())
        if path is None:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        if relative in units:
            continue
        text = path.read_text(encoding="utf-8")
        units[relative] = (text, True)
        pending.extend(_script_names(text))

    return units


def continue_on_error_steps() -> list:
    """`(label, step)` for every step on this path that tolerates its own failure."""
    found = []
    for step in _validate_steps():
        if step.get("continueOnError"):
            found.append((f"governance-approval.yml :: {_step_label(step)}", step))
        template = step.get("template")
        if not template:
            continue
        parsed = yaml.safe_load((PIPELINE_DIR / template).read_text(encoding="utf-8"))
        for inner in parsed.get("steps", []):
            if inner.get("continueOnError"):
                found.append((f"azure-pipelines/{template} :: {_step_label(inner)}", inner))
    return found


class ValidateStageNeverReportsIssuesTest(unittest.TestCase):
    """The class-closing check. A new instance anywhere on the path fails here."""

    def test_nothing_on_the_validate_path_raises_a_build_warning(self):
        for label, (text, powershell) in sorted(validate_path().items()):
            executable = _without_comments(text, powershell=powershell)
            for marker in WARNING_MARKERS:
                with self.subTest(unit=label, marker=marker):
                    if ACKNOWLEDGED_ISSUE_SOURCES.get(label):
                        continue
                    self.assertNotIn(
                        marker,
                        executable,
                        f"{label} emits {marker!r}. Azure DevOps then marks the task "
                        "SucceededWithIssues and the run PartiallySucceeded, and the "
                        "Publish stage refuses this run as an evidence source -- so the "
                        "approval granted on this pull request could never be spent. "
                        "Print the condition and upload it to the run summary instead, "
                        "or add this unit to ACKNOWLEDGED_ISSUE_SOURCES with a reason.",
                    )

    def test_nothing_on_the_validate_path_redirects_a_command_s_stderr(self):
        """`2>$null` silences nothing here. It fails the step.

        The agents run Windows PowerShell with `$ErrorActionPreference` at
        `stop`, where a redirected stderr line becomes a terminating error, and
        git writes ordinary progress to stderr.
        """
        for label, (text, powershell) in sorted(validate_path().items()):
            with self.subTest(unit=label):
                self.assertNotRegex(
                    _without_comments(text, powershell=powershell), r"2>\s*(\$null|&1)"
                )

    def test_nothing_on_the_validate_path_runs_under_continue_on_error(self):
        """A continueOnError task that fails is SucceededWithIssues too."""
        for label, _ in continue_on_error_steps():
            with self.subTest(unit=label):
                self.assertIn(
                    label,
                    ACKNOWLEDGED_ISSUE_SOURCES,
                    f"{label} sets continueOnError. A failure there marks the run "
                    "PartiallySucceeded, which costs the approval its only carrier to "
                    "the merge build. Handle the anticipated failure explicitly and "
                    "exit 0, and let anything else fail.",
                )

    def test_the_coupling_that_makes_this_matter_is_still_in_place(self):
        """Both halves, in one assertion, because neither is safe to read alone.

        The download refuses a partial run *and* the stage produces no warnings.
        Relaxing the download would have hidden the defect and would also have
        made the download accept a run where something genuinely unexpected
        happened, which is the thing it exists to reject.
        """
        pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        publish = next(entry for entry in pipeline["stages"] if entry["stage"] == "Publish")
        steps = publish["jobs"][0]["strategy"]["runOnce"]["deploy"]["steps"]
        download = next(
            step
            for step in steps
            if step.get("inputs", {}).get("artifactName") == "governance-approval"
        )
        # The download names one run, and the step before it chooses that run from
        # the ones Azure DevOps reports as completed and succeeded.
        self.assertEqual(download["inputs"]["pipelineId"], "$(approvedRunId)")
        script = (REPO_ROOT / "scripts/approval/Confirm-PullRequestApproval.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn("statusFilter=completed&resultFilter=succeeded", script)
        self.assertEqual(continue_on_error_steps(), [])

    def test_every_script_the_validate_stage_names_exists(self):
        """A misspelled script name is a step that fails for an unrelated reason."""
        scripts = _repo_scripts()
        for label, (text, powershell) in sorted(validate_path().items()):
            for name in sorted(_script_names(_without_comments(text, powershell=powershell))):
                with self.subTest(unit=label, script=name):
                    self.assertIn(name, scripts)


class SuppressedConditionsStayVisibleTest(unittest.TestCase):
    """Not warning is not the same as not saying. Each condition is still legible."""

    def test_each_note_emitting_file_says_it_twice(self):
        """Once in the step log, once in the run summary. Neither sets a result."""
        for relative in NOTE_EMITTING_FILES:
            text = (REPO_ROOT / relative).read_text(encoding="utf-8")
            for marker in VISIBLE_NOTE_MARKERS:
                with self.subTest(file=relative, marker=marker):
                    self.assertIn(marker, text)

    def test_an_absent_optional_variable_is_reported_and_named(self):
        """The Teams flow URL is the only optional variable, and may be absent."""
        template = yaml.safe_load(
            (PIPELINE_DIR / "templates/require-variables.yml").read_text(encoding="utf-8")
        )
        script = template["steps"][0]["powershell"]
        self.assertIn("$notes += ", script)
        self.assertIn("degradedWhenMissing", script)
        self.assertIn("GOVERNANCE NOTE:", script)

        guard = next(
            step
            for step in _validate_steps()
            if step.get("template") == "templates/require-variables.yml"
        )
        self.assertEqual(guard["parameters"]["optional"], ["TEAMS-NOTIFICATION-FLOW-URL"])
        self.assertTrue(guard["parameters"]["degradedWhenMissing"])

    def test_a_missing_retention_lease_is_reported_and_still_not_fatal(self):
        """The permission is a one-time grant; its absence is a durability gap."""
        text = (PIPELINE_DIR / "templates/retain-run.yml").read_text(encoding="utf-8")
        script = yaml.safe_load(text)["steps"][0]["powershell"]
        self.assertIn("function Report-Problem", script)
        self.assertIn("uploadsummary", script)
        # The fail-closed switch is untouched: a caller who wants a lease failure
        # to be fatal still gets an error and a non-zero exit.
        self.assertIn("##vso[task.logissue type=error]", script)
        self.assertIn("failOnError", script)

    def test_a_missing_teams_flow_and_a_refused_post_both_report(self):
        script = (REPO_ROOT / "scripts/approval/Send-ApprovalNotification.ps1").read_text(
            encoding="utf-8"
        )
        calls = re.findall(r"^\s*Write-GovernanceNote \"", script, re.MULTILINE)
        self.assertEqual(len(calls), 2)
        self.assertIn("function Write-GovernanceNote", script)


class BaselineComparisonTest(unittest.TestCase):
    """The step whose tolerated failure was the blocker."""

    def _step(self) -> dict:
        return next(
            step
            for step in _validate_steps()
            if step.get("displayName") == "Compute baseline publication fingerprint"
        )

    def test_it_no_longer_tolerates_its_own_failure(self):
        self.assertNotIn("continueOnError", self._step())

    def test_a_baseline_that_cannot_be_built_exits_zero_and_says_why(self):
        """Detection already treats a missing baseline as requiring approval."""
        script = self._step()["powershell"]
        self.assertIn("$handled", script)
        self.assertIn("exit 0", script)
        self.assertIn("GOVERNANCE NOTE:", script)
        self.assertIn("uploadsummary", script)

    def test_an_unanticipated_failure_still_fails_the_stage(self):
        """Otherwise a real defect reaches the approval record as "no baseline"."""
        script = self._step()["powershell"]
        self.assertIn("$unexpected", script)
        self.assertIn("##vso[task.logissue type=error]", script)
        self.assertIn("exit 1", script)

    def test_the_three_anticipated_failures_are_each_classified(self):
        """Checkout, the target branch's own build, and the fingerprint."""
        script = self._step()["powershell"]
        for fragment in ("could not be checked out", "own build failed", "fingerprint could not be computed"):
            with self.subTest(anticipated=fragment):
                self.assertIn(fragment, script)

    def test_the_missing_baseline_still_removes_the_stale_fingerprint_file(self):
        """Detection reads the file's presence, so a leftover would compare wrongly."""
        script = self._step()["powershell"]
        self.assertIn("Remove-Item", script)
        self.assertIn("baseFingerprintFile", script)


class PythonCommandsRaiseNoBuildWarningsTest(unittest.TestCase):
    """The other half of the path: the CLI the Validate stage shells out to.

    `cli._pipeline_warning` emits a real `logissue type=warning` when `TF_BUILD` is
    set, which is exactly the state the Validate stage runs in. It is correct
    where it is used -- a redirected publish and an expiring credential are things
    somebody must see -- so the property to hold is that none of its call sites is
    reachable from the commands this stage runs.
    """

    def _validate_command_lines(self) -> str:
        return "\n".join(_step_body(step) for step in _validate_steps())

    def test_the_warning_helper_has_only_the_call_sites_this_test_knows_about(self):
        source = CLI_PATH.read_text(encoding="utf-8")
        enclosing = []
        current = ""
        for line in source.splitlines():
            match = re.match(r"^def (\w+)", line)
            if match:
                current = match.group(1)
            if "_pipeline_warning(" in line and not line.strip().startswith("def "):
                enclosing.append(current)
        self.assertEqual(
            sorted(set(enclosing)),
            ["_announce_target", "_handle_check_credential", "_report_credential_warnings"],
            "A new _pipeline_warning call site appeared. Check whether the Validate "
            "stage can reach it: a warning raised there marks the run "
            "PartiallySucceeded and the merge build refuses its approval evidence.",
        )

    def test_the_validate_stage_never_redirects_a_publish(self):
        """`--site-url` and friends are what make `_announce_target` warn."""
        commands = self._validate_command_lines()
        for flag in ("--site-url", "--tenant-id", "--client-id"):
            with self.subTest(flag=flag):
                self.assertNotIn(flag, commands)

    def test_the_validate_stage_does_not_run_the_credential_check(self):
        """It has its own scheduled pipeline, where a warning costs nothing."""
        self.assertNotIn("check-credential", self._validate_command_lines())

    def test_no_target_the_validate_stage_publishes_reports_credential_warnings(self):
        """`_report_credential_warnings` reads a `warnings` key only one target sets."""
        warning_targets = {
            path.stem
            for path in sorted((REPO_ROOT / "docs_studio_publish/targets").glob("*.py"))
            if "credential_warnings(" in path.read_text(encoding="utf-8")
            and path.stem != "base"
        }
        self.assertEqual(warning_targets, {"sharepoint_site"})

        invoked = set(re.findall(r"--target\s+(\w+)", self._validate_command_lines()))
        self.assertTrue(invoked, "the Validate stage should still publish some targets")
        self.assertEqual(invoked & warning_targets, set())


if __name__ == "__main__":
    unittest.main()
