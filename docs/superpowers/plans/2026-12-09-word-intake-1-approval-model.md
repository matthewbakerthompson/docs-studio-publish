# Word intake, plan 1: the approval model — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Teach the toolchain's sign-offs the revised approval model. That
means:

- two fingerprints, the full text and the requirements;
- four kinds of sign-off;
- minor sign-offs that carry approvals over;
- per-status rules for which kinds a record needs;
- a one-time baseline that leaves existing approvals standing;
- an `--adopt` check tying ARB's decision to the text the SVP approved.

**Architecture:**

- A new `governance/approval_rules.py` parses `governance.yaml`'s `approval`
  block once, for both of the toolchain's readers of that file:
  `governance/config.py` and `governance_repo.py`.
- A new `governance/fingerprints.py` computes the requirements fingerprint.
- `derive.py` gains `mask_derived`, so that both fingerprints leave derived
  text out. The neutral resolver leaves organization settings as names.
- `governance/signoffs.py` and `governance/board.py` carry kinds, the
  carried-over standing and the baseline (a new `governance/baseline.py`)
  through to `record_governance.py` and the quality gate.

**Tech Stack:** Python 3 standard library only (as the governance package
is today), unittest-style tests run with pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-word-intake-design.md`, sections
6.7 and 6.10 and the 2026-12-09 decisions in section 2. Roadmap:
`docs/superpowers/plans/2026-12-09-word-intake-roadmap.md`.

## Global Constraints

**Kinds and fingerprints**

- The sign-off kinds, exactly: `editorial`, `adoption_review`, `board`,
  `minor`. A `governance-signoff/1` file has no kind and reads as `board`.
- The new sign-off format is `governance-signoff/2`. It requires `kind` and
  `requirements_sha256`. It requires `amends` exactly when `kind` is `minor`.
- The full-text fingerprint is today's `approval_digest` (fields and neutral
  text, less `LIFECYCLE`). It also leaves out:
  - everything `derive` writes, masked as `<derived>`;
  - every organization setting (`{{organization}}` and any key under
    `governance.yaml` `variables:`), left as `<key>`, the way `{{today}}`
    is left as `<today>` today.

**The `approval:` block**

- Unknown keys under `approval:` are an error. It takes `require` and
  `requirements` only.
- `require` keeps today's list form: `require: [Adopted, Deprecated]` means
  each listed status needs a `board` sign-off. Behaviour is unchanged for
  repositories that do not switch to the mapping form.
- The mapping form names the kinds each status needs:

  ```yaml
  require:
    Proposed: [editorial, adoption_review]
    Adopted: [editorial, adoption_review, board]
    Deprecated: [editorial, adoption_review, board]
  ```

  These are the spec's proposed defaults. The public governance repository
  keeps its list form in this plan.
- Default `approval.requirements`, matched by heading name, not number:
  - `standard`:
    - sections `Standard Statements`, `Applicability`,
      `Exceptions and Considerations`, `Verification & Evidence`;
    - fields `title`, `severity`, `is_key_control`, `required_fields`,
      `evidence_types`, `verification_summary`.
  - `pattern`:
    - sections `When to use / when not to use`,
      `Standards & principles traceability`, `Architecture`,
      `Pattern steps`, `Required configuration / standards-aligned defaults`,
      `Verification / capture`, `Compliance notes / exceptions`;
    - no fields.
  - Any other record kind (principles, documents) has no requirements parts.
    Its requirements fingerprint is its full-text fingerprint, so every change
    to one takes the full route. This is the conservative reading of the
    spec's silence.

**The baseline**

- The file is `register/baseline.v1.json`, format `governance-baseline/1`
  (paths key `baseline`). It is written once by `signoff baseline`, and
  refused if it already exists.
- Each entry records the record's full-text fingerprint and its governed
  status when the baseline was written; a record that already had sign-offs
  is left out. A record whose present full-text fingerprint equals its entry
  is covered for the kinds the current rules require for the entry's status
  (an in-force status the rules do not name taking Adopted's kinds); a Draft
  entry covers nothing. This holds even if sign-offs exist on that same
  text, so ARB can adopt a baseline record, except that a later rejection,
  deferral or revoked approval of a kind on that text ends the cover for
  that kind.
- A minor sign-off can never amend baseline text. It amends only text that
  has a recorded `governance-signoff/2` approval.

**The `--adopt` check and the gate**

- `--adopt` checks the text only when the rules require `adoption_review`
  for `Adopted`. With the list form, `--adopt` behaves exactly as today.
- Quality-gate codes:
  - Keep `adopted_signoff_missing` for in-force records (Adopted,
    Deprecated).
  - Add `signoff_missing` for any other status the rules name.
  - `board.record_errors` filters both codes.

## Review Focus

The inputs most likely to bite that no task's main tests cover. Each one's
test is added to the owning task.

1. **A record saved with CRLF line endings** (a Windows author) must
   fingerprint the same as the LF file, with both fingerprints and the
   masking intact. Task 3.
2. **A heading written slightly differently.** `## 3 Applicability`,
   `## 3. applicability ` and `### 3) Applicability (scope)` all match the
   configured `Applicability`. Task 3.
3. **A requirements section a record does not have** (a pattern with no
   section 11). The fingerprint is stable and computes without error. Adding
   the section later changes it. Task 3.
4. **A minor sign-off whose `amends` is its own text, or a cycle of two minor
   sign-offs.** The standing terminates and carries nothing from the cycle.
   Task 5.
5. **A hand-edited or malformed baseline**: bad JSON, a wrong format, a
   non-hash value, an unknown record id. It is reported as a problem by
   `signoff list` and the build, never a crash, and an unreadable baseline
   exempts nothing. Task 6.

---

### Task 1: One parser for the `approval` block

**Files:**
- Create: `docs_studio_publish/governance/approval_rules.py`
- Modify:
  - `docs_studio_publish/governance/config.py`: replace `_required` (147-165)
    with the new parser; give `Config` an `approval` field; update the
    scaffold comment (around 260-266) to show both forms.
  - `docs_studio_publish/governance_repo.py`: lines 165-180 and
    `apply_lifecycle`.
  - `docs_studio_publish/lifecycle.py`: `GovernancePolicy` (185-215),
    `from_mapping` (around 335), and its mapping output (around 350).
- Test:
  - `scripts/testing/publish/test_approval_rules.py` (new)
  - `scripts/testing/publish/test_record_governance.py`

**Interfaces:**
- Produces, in `approval_rules.py`:
  - `KINDS: Tuple[str, ...] = ("editorial", "adoption_review", "board", "minor")`
  - `class ApprovalRulesError(ValueError)`
  - `@dataclass(frozen=True) class RequirementParts: sections: Tuple[str, ...]; fields: Tuple[str, ...]`
  - `DEFAULT_REQUIREMENTS: Dict[str, RequirementParts]`, keyed `"standard"` and
    `"pattern"`, with the values in Global Constraints.
  - `@dataclass(frozen=True) class ApprovalRules`:
    - `require: Mapping[str, Tuple[str, ...]]`
    - `requirements: Mapping[str, RequirementParts]`
    - `kinds_for(status: str) -> Tuple[str, ...]` (case-insensitive; `()`
      when not named)
    - `parts_for(record_kind: str) -> Optional[RequirementParts]`
  - `parse_approval(value: Any, where: str = "governance.yaml") -> ApprovalRules`
- Produces elsewhere:
  - `Config.approval: ApprovalRules`. `Config.signoff_required` stays the
    frozenset of statuses `require` names.
  - `GovernanceManifest.signoff_kinds: Dict[str, Tuple[str, ...]]`
  - `apply_lifecycle` writes `governance["signoff_kinds"]` as status to a
    list of kinds.
  - `GovernancePolicy.signoff_kinds: Mapping[str, Tuple[str, ...]]`, plus
    `GovernancePolicy.required_kinds(status: str) -> Tuple[str, ...]`. That
    returns the mapped kinds, else `("board",)` when `requires_signoff(status)`
    is true, else `()`.

- [ ] **Step 1: Write the failing tests** in `test_approval_rules.py`:

```python
class ParseApprovalTest(unittest.TestCase):
    def test_the_list_form_means_a_board_signoff(self):
        rules = parse_approval({"require": ["Adopted", "Deprecated"]})
        self.assertEqual(rules.kinds_for("Adopted"), ("board",))
        self.assertEqual(rules.kinds_for("deprecated"), ("board",))
        self.assertEqual(rules.kinds_for("Proposed"), ())

    def test_a_single_status_reads_like_a_list_of_one(self):
        self.assertEqual(parse_approval({"require": "Adopted"}).kinds_for("Adopted"), ("board",))

    def test_the_mapping_form_names_kinds_per_status(self):
        rules = parse_approval({"require": {"Proposed": ["editorial", "adoption_review"],
                                            "Adopted": ["editorial", "adoption_review", "board"]}})
        self.assertEqual(rules.kinds_for("Proposed"), ("editorial", "adoption_review"))
        self.assertEqual(rules.kinds_for("Adopted"), ("editorial", "adoption_review", "board"))

    def test_none_and_absent_require_nothing(self):
        for value in (None, "", {"require": "none"}, {"require": []}):
            self.assertEqual(dict(parse_approval(value).require), {})

    def test_an_unknown_kind_status_or_key_is_refused(self):
        for bad in ({"require": {"Adopted": ["chair"]}}, {"require": ["Approved-ish"]}, {"needs": ["Adopted"]}):
            with self.assertRaises(ApprovalRulesError):
                parse_approval(bad)

    def test_requirements_default_and_override_per_record_kind(self):
        rules = parse_approval(None)
        self.assertIn("Standard Statements", rules.parts_for("standard").sections)
        self.assertEqual(rules.parts_for("pattern").fields, ())
        self.assertIsNone(rules.parts_for("principle"))
        custom = parse_approval({"requirements": {"principle": {"sections": ["Statement"], "fields": []}}})
        self.assertEqual(custom.parts_for("principle").sections, ("Statement",))
        self.assertEqual(custom.parts_for("standard"), DEFAULT_REQUIREMENTS["standard"])

    def test_the_policy_keeps_reading_the_list_form(self):
        policy = GovernancePolicy(signoff_required=("Adopted",))
        self.assertEqual(policy.required_kinds("Adopted"), ("board",))
        mapped = GovernancePolicy(signoff_kinds={"Proposed": ("editorial", "adoption_review")})
        self.assertEqual(mapped.required_kinds("proposed"), ("editorial", "adoption_review"))
```

In `test_record_governance.py`, add a manifest test beside
`test_the_manifest_rule_and_organization_reach_the_policy`. It writes the
mapping form into a copy's `governance.yaml` and asserts:

- `GovernancePolicy.from_mapping(apply_manifest({}, load_manifest(root))["governance"]).required_kinds("Proposed")`
  is `("editorial", "adoption_review")`;
- `load_config(root).approval.kinds_for("Adopted")` ends with `"board"`.

- [ ] **Step 2: Run them and see them fail**

Run: `python -m pytest scripts/testing/publish/test_approval_rules.py scripts/testing/publish/test_record_governance.py -q`
Expected: FAIL. `approval_rules` doesn't exist, and `required_kinds` isn't
an attribute.

- [ ] **Step 3: Implement `parse_approval` and wire it into the three readers**

- Validate statuses against `governance.lifecycle.VOCABULARY`, as `_required`
  does today, and reuse its `none`/`false`/`no` words.
- Record kinds under `requirements` are `standard`, `pattern` and
  `principle`. A record kind given there replaces that kind's default
  entirely.
- `governance_repo.py` turns `ApprovalRulesError` into `GovernanceRepoError`.

- [ ] **Step 4: Run them and see them pass, with the existing suite around them**

Run: `python -m pytest scripts/testing/publish/test_approval_rules.py scripts/testing/publish/test_record_governance.py scripts/testing/publish/test_board.py scripts/testing/publish/test_lifecycle_and_adoption.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/governance/approval_rules.py docs_studio_publish/governance/config.py docs_studio_publish/governance_repo.py docs_studio_publish/lifecycle.py scripts/testing/publish/test_approval_rules.py scripts/testing/publish/test_record_governance.py
git commit -m "Read approval.require by status and kind, and approval.requirements, in one parser"
```

---

### Task 2: The full-text fingerprint leaves out derived text and organization settings

**Files:**
- Modify:
  - `docs_studio_publish/derive.py`: add `DERIVED` and `mask_derived`
    beside the derive functions.
  - `docs_studio_publish/governance/singlesource.py`: `Resolver._variables`
    (around 286-305).
  - `docs_studio_publish/governance/signoffs.py`: `approval_digest` (84-89).
- Test:
  - `scripts/testing/publish/test_derive.py`
  - `scripts/testing/publish/test_signoff_kinds.py` (new, corpus-based,
    with the same copy-the-repository `setUp` as
    `test_board.py::SignoffRegisterTest`)

**Interfaces:**
- Produces:
  - `derive.DERIVED = "<derived>"`
  - `derive.mask_derived(kind: str, text: str) -> str`. It knows three
    kinds; any other kind's text is returned unchanged:
    - `"standard"`: the bullets after `PRINCIPLES_LEAD`, `PATTERNS_LEAD` and
      `REFERENCES_LEAD` become one `- <derived>` bullet each, and the bodies
      of sections 5.2.1, 5.2.2 and 5.2.3 become `<derived>`.
    - `"principle"`: the bodies of section 5 (Related Standards) and
      section 6 (Related Patterns) become `<derived>`.
    - `"pattern"`: each labelled id line in the "Satisfies standards" and
      "Derived from principles" blocks becomes `` - `ID` — <derived> ``. The
      id stays and the title goes.
  - `approval_digest(record, neutral_text)` hashes
    `approval_text(mask_derived(record.kind, neutral_text))`. Its signature
    is unchanged.
  - With `neutral=True`, the Resolver renders `{{organization}}`, and any
    `{{a.b}}` whose first segment is a key of `config.variables` that the
    record's own fields do not override, as `<a.b>`.

- [ ] **Step 1: Write the failing tests**

In `test_derive.py`:

```python
def test_masking_a_standard_hides_what_derive_writes_and_keeps_the_rest(self):
    text = STANDARD.format(sid="SEC-01", title="T", principles="SRD-01", related="SEC-02")
    masked = mask_derived("standard", text)
    self.assertNotIn("A stale title", masked)
    self.assertNotIn("No approved pattern linked yet.", masked)
    self.assertIn("- <derived>", masked)
    self.assertIn("- R01 (must): Something must be true.", masked)
    self.assertIn("Examples.", masked)
    self.assertEqual(masked, mask_derived("standard", masked))

def test_masking_a_pattern_keeps_the_ids_and_drops_the_titles(self):
    masked = mask_derived("pattern", PATTERN)
    self.assertIn("- `SEC-01` — <derived>", masked)
    self.assertIn("- `SRD-01` — <derived>", masked)
    self.assertNotIn("A title from some other numbering", masked)
```

`STANDARD` and `PATTERN` are the file's existing module fixtures.

In `test_signoff_kinds.py`, on a copy of the governance repository with
record `AI-07`:

```python
def test_a_derived_change_keeps_the_approval(self):
    self.record()
    self.edit("#### 5.2.3 Satisfied by Patterns\n\n", "#### 5.2.3 Satisfied by Patterns\n\n- PAT-999 — Imaginary\n")
    self.assertEqual(self.state()["state"], "approved")

def test_filling_in_the_organization_keeps_the_approval(self):
    self.record()
    before = self.resolved_text()                      # non-neutral Resolver(...).resolve(record).text
    yaml = self.root / "governance.yaml"
    text = yaml.read_text(encoding="utf-8")
    for old, new in (("organization: <YOUR_ORG>", "organization: Example Org"),
                     ("    governance: Architecture Review Board", "    governance: Example Board"),
                     ("  system:\n    name: <YOUR_ORG>", "  system:\n    name: Example Org")):
        self.assertEqual(text.count(old), 1, old)
        text = text.replace(old, new)
    yaml.write_text(text, encoding="utf-8")
    self.assertNotEqual(before, self.resolved_text())  # the settings really reach the text
    self.assertEqual(self.state()["state"], "approved")

def test_an_edit_to_authored_text_still_makes_it_stale(self):
    self.record()
    self.edit("validated before it is used", "checked before it is used")
    self.assertEqual(self.state()["state"], "stale")
```

`record()`, `state()` and `edit(old, new)` are the `test_board.py` helpers:
`edit` replaces exactly one occurrence in AI-07's file and asserts it found
it. `resolved_text()` is
`Resolver(load_config(root), TODAY, relation_values(corpus)).resolve(corpus.get("AI-07")).text`.

- [ ] **Step 2: Run them and see them fail**

Run: `python -m pytest scripts/testing/publish/test_derive.py scripts/testing/publish/test_signoff_kinds.py -q`
Expected: FAIL. `mask_derived` is undefined, and the derived and
organization edits report `stale`.

- [ ] **Step 3: Implement `mask_derived`, the neutral settings and the masked digest**

- `mask_derived` reuses `_replace_bullets_after`, `_replace_section` and
  `_relabel_block`, with the same headings and `until` patterns that
  `derive_standard`, `derive_principle` and `derive_pattern` use. For
  patterns, pass a titles mapping that answers `<derived>` for every id.
- `signoffs.py` imports `mask_derived` inside `approval_digest`, to avoid an
  import cycle.

- [ ] **Step 4: Run them and see them pass, with the sign-off tests**

Run: `python -m pytest scripts/testing/publish/test_derive.py scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_board.py scripts/testing/publish/test_record_governance.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/derive.py docs_studio_publish/governance/singlesource.py docs_studio_publish/governance/signoffs.py scripts/testing/publish/test_derive.py scripts/testing/publish/test_signoff_kinds.py
git commit -m "Leave derived text and organization settings out of what a sign-off binds to"
```

---

### Task 3: The requirements fingerprint

**Files:**
- Create: `docs_studio_publish/governance/fingerprints.py`
- Modify:
  - `docs_studio_publish/governance/board.py`: `Board` gets a
    `requirements` field, computed in `prepare` (50-63).
  - `docs_studio_publish/governance/signoffs.py`: `approval_digest`
    normalizes `\r\n` to `\n` before masking, as `requirements_digest` does.
- Test: `scripts/testing/publish/test_signoff_kinds.py`

**Interfaces:**
- Consumes:
  - `ApprovalRules.parts_for` and `RequirementParts` (Task 1)
  - `mask_derived` (Task 2)
  - `approval_text`, `approval_digest` and `_plain` from `signoffs.py`
  - `canonical` and `sha256` from `governance/fingerprint.py`
- Produces:
  - `normalize_heading(line: str) -> str`:
    1. strip the leading `#`s and spaces;
    2. strip a leading number token matching `^\d+(?:\.\d+)*[.)]?\s+`;
    3. strip a trailing ` (…)`;
    4. casefold and collapse whitespace.

    So `## 7) Verification / capture (how we prove pattern adoption)` becomes
    `verification / capture`.
  - `extract_sections(text: str, names: Sequence[str]) -> Dict[str, str]`.
    The keys are the normalized names. Each value runs from the matching
    heading line through to the next heading of the same or a higher level,
    or is `""` when absent. Line endings are normalized to `\n` first.
  - `requirements_digest(record: Record, neutral_text: str, parts: Optional[RequirementParts]) -> str`.
    - With `parts=None` it returns `approval_digest(record, neutral_text)`.
    - Otherwise it returns
      `sha256(canonical({"id": record.id, "fields": {f: _plain(record.title if f == "title" else record.meta.get(f)) for f in parts.fields}, "sections": extract_sections(approval_text(mask_derived(record.kind, neutral_text)), parts.sections)}))`.
  - `Board.requirements: Dict[str, str]`: record id to requirements
    fingerprint, computed with `config.approval.parts_for(record.kind)`.

- [ ] **Step 1: Write the failing tests** in `test_signoff_kinds.py`:

```python
def fingerprints(self, rid):
    board = prepare(self.root, TODAY)
    return board.digests[rid], board.requirements[rid]

def test_an_owner_change_moves_only_the_full_text(self):
    full, req = self.fingerprints("AI-07")
    self.edit("owner: InfoSec", "owner: Security Architecture")
    self.assertNotEqual(self.fingerprints("AI-07")[0], full)
    self.assertEqual(self.fingerprints("AI-07")[1], req)

def test_an_example_change_moves_only_the_full_text(self):
    full, req = self.fingerprints("AI-07")
    self.edit("### 2.2 Practical Examples\n\n", "### 2.2 Practical Examples\n\nA new example.\n\n")
    self.assertEqual(self.fingerprints("AI-07")[1], req)

def test_a_statement_change_moves_both(self):
    full, req = self.fingerprints("AI-07")
    self.edit("validated before it is used", "checked before it is used")
    self.assertNotEqual(self.fingerprints("AI-07")[1], req)

def test_a_pattern_check_moves_the_requirements_and_an_operational_note_does_not(self):
    full, req = self.fingerprints("PAT-001")
    self.edit_file(self.pattern("PAT-001"), "## 9) Operational considerations\n\n",
                   "## 9) Operational considerations\n\nA note.\n\n")
    self.assertEqual(self.fingerprints("PAT-001")[1], req)
    self.edit_file(self.pattern("PAT-001"), "## 7) Verification / capture (how we prove pattern adoption)\n\n",
                   "## 7) Verification / capture (how we prove pattern adoption)\n\nAlso check X.\n\n")
    self.assertNotEqual(self.fingerprints("PAT-001")[1], req)

def test_a_principle_has_no_requirements_parts(self):
    board = prepare(self.root, TODAY)
    pid = board.corpus.ids("principle")[0]
    self.assertEqual(board.requirements[pid], board.digests[pid])
```

Review Focus tests, in the same file:

```python
def test_crlf_and_lf_fingerprint_the_same(self):
    before = self.fingerprints("AI-07")
    raw = self.doc.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    self.doc.write_bytes(raw)
    self.assertEqual(self.fingerprints("AI-07"), before)

def test_headings_match_by_name_not_numbering(self):
    for line in ("## 3 Applicability", "## 3. applicability ", "### 3) Applicability (scope)"):
        self.assertEqual(normalize_heading(line), "applicability")
    self.assertEqual(normalize_heading("## 7) Verification / capture (how we prove pattern adoption)"),
                     "verification / capture")

def test_a_missing_requirements_section_is_stable_until_added(self):
    text = "# T\n\n## 2) When to use / when not to use\n\nUse it.\n"
    self.assertEqual(extract_sections(text, ["Compliance notes / exceptions"]),
                     {"compliance notes / exceptions": ""})
    added = text + "\n## 11) Compliance notes / exceptions\n\nNone.\n"
    self.assertNotEqual(extract_sections(added, ["Compliance notes / exceptions"])["compliance notes / exceptions"], "")
```

`edit_file(path, old, new)` generalizes `edit`. `pattern(pid)` finds
`patterns/<pid>_*.md` in the copy.

- [ ] **Step 2: Run them and see them fail**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py -q`
Expected: FAIL. `Board` has no attribute `requirements`, and
`fingerprints` can't be imported.

- [ ] **Step 3: Implement `fingerprints.py` and `Board.requirements`**

- [ ] **Step 4: Run them and see them pass**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_board.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/governance/fingerprints.py docs_studio_publish/governance/board.py scripts/testing/publish/test_signoff_kinds.py
git commit -m "Fingerprint what a record requires, by section heading, beside its full text"
```

---

### Task 4: Sign-off format 2: kinds, the requirements fingerprint and `amends`

**Files:**
- Modify:
  - `docs_studio_publish/governance/signoffs.py`: the constants (37-55),
    `Signoff` (95-165), `_problems` (168-204) and `record_signoff`
    (357-398).
  - `docs_studio_publish/governance/board.py`: `signoff_report` and `_line`.
  - `docs_studio_publish/cli.py`: the `signoff` parser (152-175) and
    `_handle_signoff` (741-752).
- Test:
  - `scripts/testing/publish/test_signoff_kinds.py`
  - `scripts/testing/publish/test_board.py`: update
    `test_the_signoff_file_is_the_registers_format`.

**Interfaces:**
- Consumes:
  - `KINDS` (Task 1)
  - `Board.requirements` (Task 3)
- Produces:
  - `FORMAT = "governance-signoff/2"` and `FORMAT_V1 = "governance-signoff/1"`.
  - `Signoff.kind -> str`, which is `"board"` when the file has none.
  - `Signoff.requirements_digest -> str`, which is `""` for a version 1
    file.
  - `Signoff.amends -> str`.
  - `record_signoff(build, record_id, decision, board, decided_by, decided, reference, evidence, chair_approved=True, conditions=(), expires="", at=None, kind="board", amends="") -> Signoff`.
    - It writes format 2, with
      `requirements_sha256 = build.requirements[record_id]` and `kind`, plus
      `amends` for a minor sign-off.
    - The sign-off id hashes `[digest, decision, board, decided, kind]`.
    - The duplicate check also compares the kind.
  - `signoff_report(..., kind: str = "board", amends: str = "")`
  - CLI: `--kind` (choices `KINDS`, default `board`) and `--amends`
    (default `""`).
  - Refusals, as `SignoffError`, with these exact words:
    - minor without `amends`: `"a minor sign-off names the text it amends (--amends <approval_sha256>)"`
    - `amends` on another kind: `"only a minor sign-off amends a text"`
    - no live format-2 approval of that digest: `"%s has no approval of the text %s to amend" % (record_id, amends[:12])`
    - requirements changed: `"what %s requires has changed since the text it amends; this change takes the full route" % record_id`

- [ ] **Step 1: Write the failing tests** in `test_signoff_kinds.py`:

```python
def test_a_signoff_file_carries_its_kind_and_both_fingerprints(self):
    self.record(kind="editorial")
    data = json.loads(next((self.root / "register/signoffs").glob("*.json")).read_text(encoding="utf-8"))
    self.assertEqual(data["format"], "governance-signoff/2")
    self.assertEqual(data["kind"], "editorial")
    self.assertRegex(data["requirements_sha256"], r"^[0-9a-f]{64}$")
    self.assertNotIn("amends", data)

def test_a_version_1_file_reads_as_a_board_signoff(self):
    self.record()
    path = next((self.root / "register/signoffs").glob("*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["format"] = "governance-signoff/1"
    for key in ("kind", "requirements_sha256"):
        data.pop(key)
    path.write_text(json.dumps(data), encoding="utf-8")
    board = prepare(self.root, TODAY)
    self.assertEqual(board.signoffs.of("AI-07")[0].kind, "board")
    self.assertEqual(board.signoffs.problems, [])

def test_a_minor_signoff_needs_the_text_it_amends(self):
    report = signoff_report(self.root, "record", "AI-07", kind="minor", **self.ARGS)
    self.assertEqual(report["exit_code"], 1)
    self.assertIn("names the text it amends", report["report"][-1])

def test_a_minor_signoff_over_a_requirements_change_is_refused(self):
    self.record(kind="board")
    old = prepare(self.root, TODAY).digests["AI-07"]
    self.edit("validated before it is used", "checked before it is used")
    report = signoff_report(self.root, "record", "AI-07", kind="minor", amends=old, **self.ARGS)
    self.assertEqual(report["exit_code"], 1)
    self.assertIn("takes the full route", report["report"][-1])
```

`ARGS` is the `test_board.py` argument dictionary. `record(**options)`
passes options through to `signoff_report`.

- [ ] **Step 2: Run them and see them fail**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py -q`
Expected: FAIL. `signoff_report` doesn't accept `kind`, and files are
written as format 1.

- [ ] **Step 3: Implement format 2 in `signoffs.py`, then thread `kind` and `amends` through `signoff_report` and the CLI**

`_line` shows the kind as a column after the decision word.

- [ ] **Step 4: Run them and see them pass, with the register tests**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_board.py -q`
Expected: PASS. `test_the_signoff_file_is_the_registers_format` is updated
to expect format 2, `kind`, and `requirements_sha256`.

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/governance/signoffs.py docs_studio_publish/governance/board.py docs_studio_publish/cli.py scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_board.py
git commit -m "Write sign-offs as format 2: a kind, the requirements fingerprint, and the text a minor change amends"
```

---

### Task 5: Standing by kind, carried over through minor sign-offs, read by the quality gate

**Files:**
- Modify:
  - `docs_studio_publish/governance/signoffs.py`: `Standing` (259-272),
    `standing` (275-294) and `describe` (297-307).
  - `docs_studio_publish/governance/board.py`: `prepare`, and the
    `record_errors` filter (96-97).
  - `docs_studio_publish/record_governance.py`: `signoffs_by_record` (59-91).
  - `docs_studio_publish/quality.py`: the sign-off part of
    `_adoption_defects` (around 507-525), plus a new `_check_status_signoffs`
    registered in `evaluate_model_quality` after `_check_adopted_content`.
- Test:
  - `scripts/testing/publish/test_signoff_kinds.py`
  - `scripts/testing/publish/test_record_governance.py`

**Interfaces:**
- Consumes:
  - `Signoff.kind`, `.requirements_digest` and `.amends` (Task 4)
  - `GovernancePolicy.required_kinds` (Task 1)
- Produces:
  - `Standing.kinds: Dict[str, Signoff]`. For each kind, the latest approving
    sign-off without issues that covers the present text, directly or carried
    over.
  - `Standing.baseline: bool` (always `False` until Task 6).
  - `standing(book, record_id, digest, on, baseline_digest: str = "") -> Standing`
  - The entity's `signoff` mapping from `signoffs_by_record` gains
    `"kinds": sorted list` and `"baseline": bool`.
  - Quality gate:
    - What counts as covered: the entity's `signoff["kinds"]`; or, when that
      key is absent and `state == "approved"`, `{"board"}`, which keeps
      today's fixtures meaningful; or every kind when `signoff["baseline"]`.
    - In-force records check `policy.required_kinds(<their own status>)`,
      under the code `adopted_signoff_missing`. The message names the
      missing kinds and keeps the words `governance.yaml approval.require`.
    - Other statuses with required kinds report `signoff_missing`:
      `f"{entity_id} is {status}, and {status} records need {', '.join(missing)} sign-off(s) on their present text (governance.yaml approval.require)."`

The carried-over coverage (this algorithm isn't fixed by the signatures):

```python
def _covering(live, digest, on, seen=frozenset()):
    direct = [s for s in live if s.digest == digest and s.decision in APPROVING and not s.issues(on)]
    out = list(direct)
    for m in direct:
        if m.kind != "minor" or not m.amends or m.amends == digest or m.amends in seen:
            continue
        anchored = any(s.digest == m.amends and s.decision in APPROVING and not s.issues(on)
                       and s.requirements_digest and s.requirements_digest == m.requirements_digest
                       for s in live)
        if anchored:
            out += _covering(live, m.amends, on, seen | {digest})
    return out
```

`state` keeps today's meaning. A valid minor sign-off on the present text
is a direct approval, so the text reads `approved`.

- [ ] **Step 1: Write the failing tests** in `test_signoff_kinds.py`:

```python
def test_a_minor_signoff_carries_the_approvals_of_the_text_it_amends(self):
    self.record(kind="editorial")
    self.record(kind="adoption_review")
    self.record(kind="board")
    old = prepare(self.root, TODAY).digests["AI-07"]
    self.edit("owner: InfoSec", "owner: Security Architecture")
    self.record(kind="minor", amends=old)
    self.assertEqual(self.state()["state"], "approved")
    self.assertEqual(self.state()["kinds"], ["adoption_review", "board", "editorial", "minor"])

def test_a_minor_signoff_amending_itself_carries_nothing(self):   # Review Focus 4
    self.record(kind="board")
    self.write_signoff(kind="minor", amends=prepare(self.root, TODAY).digests["AI-07"])  # hand-written, amends its own text
    self.assertNotIn("editorial", self.state()["kinds"])   # terminates; carries nothing new
```

`write_signoff(**fields)` writes a valid format-2 file directly into
`register/signoffs/`. It takes the present digest and requirements from
`prepare`, and lets the test set `kind` and `amends`. That is how a cycle of
two minor sign-offs is also set up: two files, each amending the other's
digest. Add that case to the same test.

In `test_record_governance.py::AdoptionBarTest`:

```python
KINDED = GovernancePolicy(signoff_kinds={"Proposed": ("editorial", "adoption_review"),
                                         "Adopted": ("editorial", "adoption_review", "board")},
                          organization="Example Organization")

def test_a_proposed_record_needs_its_kinds(self):
    model = adopted_model()
    model["standards"][0].update(status="Proposed", signoff={"state": "approved", "kinds": ["editorial"]})
    self.assertIn("signoff_missing", self.codes(model, self.KINDED))

def test_an_adopted_record_names_the_kinds_it_lacks(self):
    model = adopted_model()
    model["standards"][0].update(signoff={"state": "approved", "kinds": ["board"]}, missing_required_chunks=[])
    errors = [f for f in evaluate_model_quality(model, self.KINDED).errors if f.code == "adopted_signoff_missing"]
    self.assertTrue(errors and "editorial" in errors[0].message and "adoption_review" in errors[0].message)

def test_every_kind_present_passes(self):
    model = adopted_model()
    model["standards"][0].update(signoff={"state": "approved", "kinds": ["adoption_review", "board", "editorial"]},
                                 missing_required_chunks=[])
    self.assertNotIn("adopted_signoff_missing", self.codes(model, self.KINDED))
```

- [ ] **Step 2: Run them and see them fail**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_record_governance.py -q`
Expected: FAIL. There is no `kinds` key, and `signoff_missing` is never
raised.

- [ ] **Step 3: Implement the kinded standing, the entity mapping and the two gate checks**

- [ ] **Step 4: Run them and see them pass, with the gate's other tests**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_record_governance.py scripts/testing/publish/test_board.py scripts/testing/publish/test_model_and_quality.py scripts/testing/authoring/test_authoring_writes.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/governance/signoffs.py docs_studio_publish/governance/board.py docs_studio_publish/record_governance.py docs_studio_publish/quality.py scripts/testing/publish/test_signoff_kinds.py scripts/testing/publish/test_record_governance.py
git commit -m "Judge each record by the kinds of sign-off its status needs, carried over through minor changes"
```

---

### Task 6: The baseline, `signoff baseline`, and the `--adopt` check

**Files:**
- Create: `docs_studio_publish/governance/baseline.py`
- Modify:
  - `docs_studio_publish/governance/config.py`: add `"baseline": "register/baseline.v1.json"`
    to `DEFAULT_PATHS`.
  - `docs_studio_publish/governance/board.py`:
    - `Board.baseline`;
    - `prepare` passes `baseline_digest`;
    - `signoff_report` gains the `baseline` action and the `--adopt` check;
    - `signoff list` reports baseline problems.
  - `docs_studio_publish/governance/signoffs.py`: the `standing` state
    `"baseline"` and its `describe` wording.
  - `docs_studio_publish/record_governance.py`: in `signoffs_by_record`, the
    early return also needs no baseline file, and the words map gains
    `"baseline"`.
  - `docs_studio_publish/cli.py`: add `baseline` to the `signoff` action
    choices.
  - `docs/operations_guide.md`: a section "Approval rules and the baseline".
- Test: `scripts/testing/publish/test_signoff_kinds.py`

**Interfaces:**
- Consumes:
  - `standing(..., baseline_digest)` (Task 5)
  - `Board.digests`
  - `ApprovalRules.kinds_for` (Task 1)
- Produces, in `baseline.py`:
  - `FORMAT = "governance-baseline/1"`
  - `class BaselineError(ValueError)`
  - `@dataclass class Baseline: path: Optional[Path]; records: Dict[str, str]; problems: List[str]`
  - `read_baseline(config, known: Iterable[str]) -> Baseline`. A missing
    file gives empty records. A file that won't parse, has the wrong format
    or holds a non-hash value gives one problem and empty records. An unknown
    id gives one problem per id, and the id is dropped.
  - `write_baseline(board) -> Path`. It writes
    `{"format", "written_at" (utc_now), "commit": board.commit, "records": {id: board.digests[id]}}`
    for every record, sorted by id. It raises `BaselineError("%s exists; a baseline is written once" % rel)`
    if the file is already there, and `BaselineError("governance.yaml names no baseline path")`
    when no path is set.
- Produces elsewhere:
  - `standing` sets `baseline = (baseline_digest == digest)`. It returns
    state `"baseline"` where the state would otherwise be `"none"` or
    `"stale"`.
  - `describe` for `baseline`: `"approved before this register; exempt until its text changes"`.
  - The `--adopt` check runs in `signoff_report` before writing, only when
    `"adoption_review" in config.approval.kinds_for("Adopted")`. It passes
    when either:
    - the record's present digest equals its baseline entry; or
    - a live approving `adoption_review` sign-off with
      `reference == <given --reference>` covers the present text, directly
      or carried over (it is in the `_covering` set for the present digest).

    Otherwise it raises:
    `SignoffError("%s's present text is not the text its submission %s was approved on; take the later submission to the board" % (record_id, reference))`.
  - `signoff_report(root, "baseline")` answers with the line
    `"wrote %s: %d records" % (rel, n)` and exit code 0. A second run exits
    with code 1 and the `BaselineError` text.

- [ ] **Step 1: Write the failing tests** in `test_signoff_kinds.py`:

```python
MAPPED = ("approval:\n  require:\n    Proposed: [editorial, adoption_review]\n"
          "    Adopted: [editorial, adoption_review, board]\n    Deprecated: [editorial, adoption_review, board]\n")

def use_mapped_rules(self):
    yaml = self.root / "governance.yaml"
    text, n = re.subn(r"(?m)^approval:\n(?:  .*\n)+", self.MAPPED, yaml.read_text(encoding="utf-8"))
    self.assertEqual(n, 1)
    yaml.write_text(text, encoding="utf-8")

def test_the_baseline_is_written_once(self):
    self.assertEqual(signoff_report(self.root, "baseline")["exit_code"], 0)
    data = json.loads((self.root / "register/baseline.v1.json").read_text(encoding="utf-8"))
    self.assertEqual(data["format"], "governance-baseline/1")
    self.assertIn("AI-07", data["records"])
    again = signoff_report(self.root, "baseline")
    self.assertEqual(again["exit_code"], 1)
    self.assertIn("written once", again["report"][-1])

def test_an_unchanged_baseline_record_is_covered_and_a_changed_one_is_not(self):
    signoff_report(self.root, "baseline")
    self.assertTrue(self.state()["baseline"])
    self.edit("#### 5.2.3 Satisfied by Patterns\n\n", "#### 5.2.3 Satisfied by Patterns\n\n- PAT-999 — Imaginary\n")
    self.assertTrue(self.state()["baseline"])                 # derived edits do not count
    self.edit("validated before it is used", "checked before it is used")
    self.assertFalse(self.state().get("baseline", False))

def test_a_minor_signoff_cannot_amend_baseline_text(self):
    signoff_report(self.root, "baseline")
    old = prepare(self.root, TODAY).digests["AI-07"]
    self.edit("owner: InfoSec", "owner: Security Architecture")
    report = signoff_report(self.root, "record", "AI-07", kind="minor", amends=old, **self.ARGS)
    self.assertIn("no approval of the text", report["report"][-1])

def test_adopt_needs_the_submissions_approved_text_under_mapped_rules(self):
    self.use_mapped_rules()
    self.record(kind="editorial", reference="SUB-12")
    self.record(kind="adoption_review", reference="SUB-12")
    refused = signoff_report(self.root, "record", "AI-07", adopt=True, **dict(self.ARGS, reference="SUB-99"))
    self.assertEqual(refused["exit_code"], 1)
    self.assertIn("not the text its submission SUB-99", refused["report"][-1])
    self.record(adopt=True, reference="SUB-12")
    self.assertIn("status: Adopted", self.doc.read_text(encoding="utf-8"))

def test_adopt_accepts_a_baseline_record(self):
    self.use_mapped_rules()
    signoff_report(self.root, "baseline")
    self.record(adopt=True, reference="ARB-2026-12 item 4")

def test_adopt_under_the_list_form_is_unchanged(self):
    self.record(adopt=True)   # the copy's governance.yaml keeps require: [Adopted, Deprecated]
```

Review Focus 5:

```python
def test_a_malformed_baseline_is_reported_and_exempts_nothing(self):
    path = self.root / "register/baseline.v1.json"
    for bad in ("{not json", json.dumps({"format": "other"}),
                json.dumps({"format": "governance-baseline/1", "records": {"AI-07": "xyz"}})):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(bad, encoding="utf-8")
        listing = signoff_report(self.root, "list", "AI-07")
        self.assertEqual(listing["exit_code"], 1)
        self.assertFalse(self.state().get("baseline", False))
    path.write_text(json.dumps({"format": "governance-baseline/1", "records": {"NOPE-01": "0" * 64}}), encoding="utf-8")
    self.assertTrue(any("NOPE-01" in line for line in signoff_report(self.root, "list")["report"]))
```

- [ ] **Step 2: Run them and see them fail**

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py -q`
Expected: FAIL. There is no action `baseline`, and there is no
`baseline` key.

- [ ] **Step 3: Implement `baseline.py`, the `baseline` state, the `signoff baseline` action and the `--adopt` check**

`signoff list` adds `"error: %s" % problem` for each baseline problem, the
same way it reports sign-off problems today, and exits 1 when there is any.

- [ ] **Step 4: Write the operations guide section**

In `docs/operations_guide.md`, under "Approval rules and the baseline", cover:

- the two `require` forms, with the mapping example from Global Constraints;
- `approval.requirements` and its defaults;
- the four kinds and what a minor sign-off amends;
- `signoff baseline`, run once in the organization's own copy when it
  switches to the mapping form, then committed through a reviewed pull
  request;
- what the `--adopt` check refuses.

- [ ] **Step 5: Run the task's tests, then the full suite once** (this is the plan's last task)

Run: `python -m pytest scripts/testing/publish/test_signoff_kinds.py -q`
Expected: PASS.
Run: `python -m pytest scripts/testing -q`
Expected: PASS. If the terrane-governance sibling checkout is absent, the
parity tests skip; that is expected, because that toolchain is retired.

- [ ] **Step 6: Commit**

```bash
git add docs_studio_publish/governance/baseline.py docs_studio_publish/governance/config.py docs_studio_publish/governance/board.py docs_studio_publish/governance/signoffs.py docs_studio_publish/record_governance.py docs_studio_publish/cli.py docs/operations_guide.md scripts/testing/publish/test_signoff_kinds.py
git commit -m "Leave existing approvals standing with a one-time baseline, and tie ARB's adoption to the approved submission"
```
