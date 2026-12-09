# Word intake, plan 1: follow-ups left open

Plan 1 (the approval model) merged with these minor findings still open. The
task reviewers and the final whole-branch review all graded them minor or
"can wait". None of them weakens the integrity guarantee: each one fails
safe, or touches only wording, tests or tidiness. Each item names its file
and what to do.

## For plan 4 (approval-stage verification)

- Refuse any change to an existing `register/baseline.v1.json` in a pull
  request. The file is written once and never edited.
- A baseline entry that names a record later deleted or renumbered now fails
  the build (`signoff_register_invalid`), and nothing documents the remedy.
  Decide one: allow removing entries for records that no longer exist, or
  have the reader ignore them with a note.

## Wording and contracts

- `cli.py` (signoff action help) still says the baseline writes "the text
  every record has now". Since the fix wave it holds only records with no
  sign-off.
- `governance/signoffs.py` reports a baselined record whose only revoked
  sign-off was a rejection as "revoked", which implies an approval was
  withdrawn. The verdict is right; the wording is not. The non-baseline
  path has the same wording issue.
- The `signoff_register_problems` model key is missing from
  `docs/single_source/schemas/model.v1.schema.json`. Adding it bumps the
  minor `schema_version`.
- `governance/signoffs.py` `_problems` says "a governance-signoff/1 file has
  no kind" about a key that *is* present. It should say the key is not
  allowed on a version 1 file.
- `record_governance.py` fills a record's approval fields from its latest
  approving sign-off of any kind, which may be editorial or minor rather
  than the board's. Prefer the `board` sign-off, then `adoption_review`.
  This predates the plan.
- The plan's task steps still carry pre-fix wording in two places: "every
  kind when `signoff["baseline"]`" and the old `describe` text. The Global
  Constraints are correct.

## Robustness

- `governance/fingerprints.py` section reading:
  - the fence toggle ignores the fence character and its length;
  - an unclosed fence swallows every later heading;
  - indented and closed ATX headings are not recognized;
  - the first matching heading wins;
  - `TRAILING_NOTE` is greedy: `Foo (a) bar (b)` becomes `foo`.

  These bite only if the defect is already in approved text. Fix them
  before plan 2's converter writes records.
- `governance/singlesource.py` `_is_setting` checks only the record's own
  fields. A decision variable that shares a name with a setting would be
  neutralized. `{{#foreach}}` over a setting is not neutralized, which fails
  safe.
- `record_governance.py` now runs the strict governance `load_config` on
  every construction, which is a new way for a build to fail on an invalid
  `governance.yaml`. Index and derive already depend on it, so the risk is
  low.
- `signoff baseline` fingerprints the working tree, uncommitted edits
  included. Refuse to run, or warn, on a dirty tree. This needs git, which
  the temporary test copies don't have.
- `governance/board.py` `_check_adoption`:
  - it repeats the live filter from `standing` and imports the private
    `_covering`, so a small public helper should replace both;
  - `--adopt` with an empty `--reference` gives an odd message;
  - a reference superseded by a later approving `adoption_review` on the
    same text is refused. That matches the spec ("latest adoption_review"),
    but the message is misleading.
- `record_signoff`'s minor-anchor check accepts an incomplete approval: no
  chair, or conditions unmet. The read side excludes such an anchor, so the
  minor carries nothing.
- `signoffs.findings` and `governance/register.py` population have no
  callers. They still read `st.state` and speak of a "board sign-off".
  Delete them, or move them onto kinds, so a future caller doesn't
  reintroduce a disagreement with the gate.

## Tests to add

- A change to a requirement field (for example `severity`) moves the
  requirements fingerprint.
- Section extraction:
  - a nested subsection is included;
  - a heading inside a fence is ignored;
  - a section ends at the next heading of the same level.
- Revoked and rejected minor anchors.
- The format-2 `_problems` branches.
- `--kind` and `--amends` threaded through the CLI.
- The version 1 anchor test passes without the fix, because its file lacks
  `requirements_sha256`. Keep that key on the file so the test fails without
  the fix.
- The cycle test relies on a filename tie-break (both files have the same
  `recorded_at`). Give them distinct times.
- An approval with issues on a newer text blocks the carry.
- `describe` output.
- Recording a sign-off on a Proposed record under the mapping form.
- The minor carry-over path inside `--adopt`.
- The `signoff list` baseline summary line.
- The quality gate on a baselined record.
- Masking idempotence for patterns and principles.
- A manifest-reader test for the stricter `require` parsing.

## Performance

- `scripts/testing/publish/test_signoff_kinds.py` takes several minutes,
  because each `prepare` re-reads the corpus.
