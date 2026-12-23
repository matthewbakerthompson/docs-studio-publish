"""Sign-off kinds and what a full-text fingerprint binds to, on a private copy
of the real governance repository."""

import datetime as dt
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.derive import REFERENCES_LEAD
from docs_studio_publish.governance.approval_rules import RequirementParts
from docs_studio_publish.governance.board import prepare, signoff_report
from docs_studio_publish.governance.config import load_config
from docs_studio_publish.governance.content import Record, read_corpus
from docs_studio_publish.governance.fingerprints import extract_sections, normalize_heading, requirements_digest
from docs_studio_publish.governance.signoffs import approval_digest
from docs_studio_publish.governance.singlesource import Resolver, relation_values
from docs_studio_publish.governance_repo import load_manifest
from docs_studio_publish.record_governance import RecordGovernance

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import make_adoptable, source_root  # noqa: E402

ROOT = source_root()
TODAY = dt.date.today().isoformat()


@unittest.skipIf(ROOT is None, "no governance repository to read")
class SignoffKindsTest(unittest.TestCase):
    RECORD = "AI-07"
    ARGS = dict(decision="approved", board="ARB-TEST", by="Chair", decided=TODAY,
                reference="ARB-TEST item 1", evidence="https://example.invalid/minutes")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(".git", "artifacts", "__pycache__", "register"))
        self.doc = next((self.root / "standards").rglob(f"{self.RECORD}_*.md"))

    def record(self, **options):
        report = signoff_report(self.root, "record", self.RECORD, **dict(self.ARGS, **options))
        self.assertEqual(report["exit_code"], 0, report["report"])
        return report

    def state(self):
        entity = {"id": self.RECORD, "source_path": str(self.doc.relative_to(self.root)).replace("\\", "/")}
        RecordGovernance(load_manifest(self.root)).attach(entity, "standards")
        return entity["signoff"]

    def edit_file(self, path, old, new):
        text = path.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, old)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def edit(self, old, new):
        self.edit_file(self.doc, old, new)

    def pattern(self, pid):
        return next((self.root / "patterns").glob(f"{pid}_*.md"))

    def fingerprints(self, rid):
        board = prepare(self.root, TODAY)
        return board.digests[rid], board.requirements[rid]

    def resolved_text(self):
        config = load_config(self.root)
        corpus = read_corpus(config)
        return Resolver(config, TODAY, relation_values(corpus)).resolve(corpus.get("AI-07")).text

    def write_signoff(self, **fields):
        """A valid format 2 file written straight into the register: the present
        text and requirements unless `approval_sha256` says otherwise. A field
        given as None is left out."""
        board = prepare(self.root, TODAY)
        data = {"format": "governance-signoff/2", "record": self.RECORD, "title": "t", "version": "1",
                "approval_sha256": board.digests[self.RECORD], "requirements_sha256": board.requirements[self.RECORD],
                "kind": "board", "decision": "approved", "board": "ARB-HAND", "decided_by": ["Chair"],
                "chair_approved": True, "decided": TODAY, "conditions": [], "expires": "",
                "reference": "hand", "evidence": "https://example.invalid/hand", "commit": "",
                "recorded_at": "2026-01-01T00:00:00Z"}
        data.update(fields)
        data = {k: v for k, v in data.items() if v is not None}
        folder = self.root / "register" / "signoffs"
        folder.mkdir(parents=True, exist_ok=True)
        sid = "%s-%s-%06x" % (self.RECORD, TODAY, len(list(folder.glob("*.json"))) + 1)
        data["id"] = sid
        (folder / (sid + ".json")).write_text(json.dumps(data), encoding="utf-8")
        return data

    def test_a_minor_signoff_carries_the_approvals_of_the_text_it_amends(self):
        self.record(kind="editorial")
        self.record(kind="adoption_review")
        self.record(kind="board")
        old = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("owner: InfoSec", "owner: Security Architecture")
        self.record(kind="minor", amends=old)
        self.assertEqual(self.state()["state"], "approved")
        self.assertEqual(self.state()["kinds"], ["adoption_review", "board", "editorial", "minor"])

    def test_a_later_rejection_of_a_kind_takes_its_approval_away(self):
        self.record(kind="editorial", at="2026-01-01T00:00:00Z")
        self.record(kind="board", at="2026-01-01T00:00:01Z")
        self.assertEqual(self.state()["kinds"], ["board", "editorial"])
        self.record(kind="editorial", decision="rejected", at="2026-01-01T00:00:02Z")
        self.assertNotIn("editorial", self.state()["kinds"])
        self.assertIn("board", self.state()["kinds"])

    def test_a_rejection_of_the_amending_text_is_not_undone_by_the_text_it_amends(self):
        self.record(kind="board")
        old = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("owner: InfoSec", "owner: Security Architecture")
        self.record(kind="minor", amends=old, at="2026-01-01T00:00:00Z")
        self.record(kind="board", decision="rejected", at="2026-01-01T00:00:01Z")
        state = self.state()
        self.assertNotIn("board", state["kinds"])
        self.assertIn("minor", state["kinds"])
        entity = {"id": "AI-07", "status": "Adopted", "owner_group": "Card Platform Engineering", "signoff": state}
        from docs_studio_publish.lifecycle import GovernancePolicy
        from docs_studio_publish.quality import _adoption_defects
        codes = {c for c, _ in _adoption_defects(entity, "standards", GovernancePolicy(
            signoff_required=("Adopted",), organization="Example Organization"))}
        self.assertIn("adopted_signoff_missing", codes)

    def test_without_the_minor_signoff_nothing_is_carried(self):
        self.record(kind="editorial")
        self.edit("owner: InfoSec", "owner: Security Architecture")
        self.assertEqual(self.state()["state"], "stale")
        self.assertEqual(self.state()["kinds"], [])

    def test_a_minor_signoff_amending_itself_or_in_a_cycle_carries_nothing_new(self):   # Review Focus 4
        self.record(kind="board")
        here = prepare(self.root, TODAY).digests["AI-07"]
        self.write_signoff(kind="minor", amends=here)  # amends its own text
        self.assertEqual(self.state()["kinds"], ["board", "minor"])
        # a cycle: the present text's minor amends text Y, Y's minor amends the present text
        other = "b" * 64
        self.write_signoff(kind="minor", amends=other)
        self.write_signoff(kind="minor", amends=here, approval_sha256=other)
        state = self.state()  # returns: the walk terminates
        self.assertEqual(state["state"], "approved")
        self.assertEqual(state["kinds"], ["board", "minor"])

    def test_a_derived_change_keeps_the_approval(self):
        self.record()
        self.edit("#### 5.2.3 Satisfied by Patterns\n\n", "#### 5.2.3 Satisfied by Patterns\n\n- PAT-999 \u2014 Imaginary\n")
        self.assertEqual(self.state()["state"], "approved")

    def test_filling_in_the_organization_keeps_the_approval(self):
        self.record()
        before = self.resolved_text()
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


    def test_an_owner_change_moves_only_the_full_text(self):
        full, req = self.fingerprints("AI-07")
        self.edit("owner: InfoSec", "owner: Security Architecture")
        self.assertNotEqual(self.fingerprints("AI-07")[0], full)
        self.assertEqual(self.fingerprints("AI-07")[1], req)

    def test_an_example_change_moves_only_the_full_text(self):
        full, req = self.fingerprints("AI-07")
        self.edit("### 2.2 Practical Examples\n\n", "### 2.2 Practical Examples\n\nA new example.\n\n")
        self.assertNotEqual(self.fingerprints("AI-07")[0], full)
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

    def test_crlf_and_lf_fingerprint_the_same(self):
        before = self.fingerprints("AI-07")
        raw = self.doc.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.doc.write_bytes(raw)
        self.assertEqual(self.fingerprints("AI-07"), before)

    def test_crlf_text_given_directly_digests_like_lf(self):
        # the corpus reader already folds CRLF, so hand the digests CRLF text itself
        config = load_config(self.root)
        corpus = read_corpus(config)
        record = corpus.get("AI-07")
        lf = Resolver(config, TODAY, relation_values(corpus), neutral=True).resolve(record).text
        self.assertNotIn("\r", lf)
        crlf = lf.replace("\n", "\r\n")
        parts = config.approval.parts_for(record.kind)
        self.assertEqual(approval_digest(record, crlf), approval_digest(record, lf))
        self.assertEqual(requirements_digest(record, crlf, parts), requirements_digest(record, lf, parts))
        self.assertEqual(extract_sections(crlf, parts.sections), extract_sections(lf, parts.sections))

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
        self.assertEqual(board.signoffs.of("AI-07")[0].requirements_digest, "")
        self.assertEqual(board.signoffs.problems, [])

    def test_a_minor_signoff_needs_the_text_it_amends(self):
        report = signoff_report(self.root, "record", "AI-07", kind="minor", **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("names the text it amends", report["report"][-1])

    def test_only_a_minor_signoff_amends(self):
        self.record()
        old = prepare(self.root, TODAY).digests["AI-07"]
        report = signoff_report(self.root, "record", "AI-07", kind="editorial", amends=old, **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("only a minor sign-off amends a text", report["report"][-1])

    def test_a_minor_signoff_of_an_unapproved_text_is_refused(self):
        report = signoff_report(self.root, "record", "AI-07", kind="minor", amends="a" * 64, **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("has no approval of the text aaaaaaaaaaaa to amend", report["report"][-1])

    def test_a_minor_signoff_over_a_requirements_change_is_refused(self):
        self.record(kind="board")
        old = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("validated before it is used", "checked before it is used")
        report = signoff_report(self.root, "record", "AI-07", kind="minor", amends=old, **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("takes the full route", report["report"][-1])

    def test_a_minor_signoff_over_a_change_outside_the_requirements_is_recorded(self):
        self.record(kind="board")
        old = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("owner: InfoSec", "owner: Security Architecture")
        self.record(kind="minor", amends=old, board="ARB-TEST-2", reference="ARB-TEST item 2")
        files = [json.loads(p.read_text(encoding="utf-8")) for p in (self.root / "register/signoffs").glob("*.json")]
        minor = next(d for d in files if d["kind"] == "minor")
        self.assertEqual(minor["amends"], old)
        self.assertNotEqual(minor["approval_sha256"], old)

    def test_the_same_decision_of_another_kind_is_not_a_duplicate(self):
        self.record(kind="editorial")
        self.record(kind="adoption_review")
        report = signoff_report(self.root, "record", "AI-07", kind="editorial", **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("recorded already", report["report"][-1])

    def as_version_1(self, **keep):
        path = next((self.root / "register/signoffs").glob("*.json"))
        data = json.loads(path.read_text(encoding="utf-8"))
        data["format"] = "governance-signoff/1"
        for key in ("kind", "requirements_sha256", "amends"):
            data.pop(key, None)
        data.update(keep)
        path.write_text(json.dumps(data), encoding="utf-8")

    def legacy_digest(self, rid):
        """A record's fingerprint as this toolchain took it before sign-off kinds,
        worked out here independently: nothing masked as derived, the
        organization's settings resolved to their values, `LIFECYCLE` masked."""
        from docs_studio_publish.governance.fingerprint import canonical, sha256
        from docs_studio_publish.governance.signoffs import LIFECYCLE, _plain, approval_text

        class Before(Resolver):
            def _is_setting(self, key, record):
                return False

        config = load_config(self.root)
        corpus = read_corpus(config)
        record = corpus.get(rid)
        text = Before(config, TODAY, relation_values(corpus), neutral=True).resolve(record).text
        fields = {k: v for k, v in record.meta.items() if k not in LIFECYCLE}
        return sha256(canonical({"id": record.id, "fields": _plain(fields), "text": approval_text(text)}))

    def write_version_1(self, digest, **fields):
        return self.write_signoff(format="governance-signoff/1", kind=None, requirements_sha256=None,
                                  approval_sha256=digest, **fields)

    def test_a_version_1_approval_stands_until_its_text_changes(self):   # Ruling R7
        legacy = self.legacy_digest("AI-07")
        self.assertNotEqual(legacy, prepare(self.root, TODAY).digests["AI-07"])  # the fingerprint itself moved
        self.write_version_1(legacy)
        state = self.state()
        self.assertEqual(state["state"], "approved")
        self.assertIn("board", state["kinds"])
        self.edit("validated before it is used", "checked before it is used")
        state = self.state()
        self.assertEqual(state["state"], "stale")
        self.assertEqual(state["kinds"], [])

    def test_each_format_is_matched_only_against_its_own_fingerprint(self):   # Ruling R7
        legacy = self.legacy_digest("AI-07")
        self.write_signoff(approval_sha256=legacy)                       # format 2 on the legacy digest
        self.assertNotEqual(self.state()["state"], "approved")
        self.assertEqual(self.state()["kinds"], [])
        shutil.rmtree(self.root / "register")
        self.write_version_1(prepare(self.root, TODAY).digests["AI-07"])  # format 1 on the new digest
        self.assertNotEqual(self.state()["state"], "approved")
        self.assertEqual(self.state()["kinds"], [])

    def test_a_record_with_a_signoff_is_left_out_of_the_baseline(self):   # Ruling R7, spec 6.7
        self.record(kind="editorial")
        self.assertEqual(signoff_report(self.root, "baseline")["exit_code"], 0)
        data = json.loads((self.root / "register/baseline.v1.json").read_text(encoding="utf-8"))
        self.assertNotIn("AI-07", data["records"])
        self.assertIn("AI-01", data["records"])

    def test_a_version_1_file_with_version_2_keys_is_a_problem(self):
        for keep in ({"kind": "minor"}, {"requirements_sha256": "a" * 64}, {"amends": "a" * 64}):
            with self.subTest(keep=keep):
                self.record(kind="editorial")
                self.as_version_1(**keep)
                board = prepare(self.root, TODAY)
                shutil.rmtree(self.root / "register")
                self.assertTrue(board.signoffs.problems)
                self.assertEqual(board.signoffs.of("AI-07"), [])

    def test_a_version_1_approval_cannot_anchor_a_minor_signoff(self):
        self.record()
        old = prepare(self.root, TODAY).digests["AI-07"]
        self.as_version_1()
        self.edit("owner: InfoSec", "owner: Security Architecture")
        report = signoff_report(self.root, "record", "AI-07", kind="minor", amends=old, **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("has no approval of the text", report["report"][-1])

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
        written = signoff_report(self.root, "baseline")
        self.assertEqual(written["exit_code"], 0)
        self.assertTrue((self.root / "register/baseline.v1.json").is_file())
        old = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("owner: InfoSec", "owner: Security Architecture")
        report = signoff_report(self.root, "record", "AI-07", kind="minor", amends=old, **self.ARGS)
        self.assertEqual(report["exit_code"], 1)
        self.assertIn("no approval of the text", report["report"][-1])

    def test_adopt_needs_the_submissions_approved_text_under_mapped_rules(self):
        self.use_mapped_rules()
        self.record(kind="editorial", reference="SUB-12")
        self.record(kind="adoption_review", reference="SUB-12")
        refused = signoff_report(self.root, "record", "AI-07", adopt=True, **dict(self.ARGS, reference="SUB-99"))
        self.assertEqual(refused["exit_code"], 1)
        self.assertIn("not the text its submission SUB-99", refused["report"][-1])
        make_adoptable(self.root, self.doc)
        self.record(adopt=True, reference="SUB-12")
        self.assertIn("status: Adopted", self.doc.read_text(encoding="utf-8"))

    def set_status(self, rid, old, new):
        self.edit_file(self.doc_of(rid), "\nstatus: %s\n" % old, "\nstatus: %s\n" % new)

    def doc_of(self, rid):
        return next((self.root / "standards").rglob(f"{rid}_*.md"))

    def state_of(self, rid):
        entity = {"id": rid, "source_path": str(self.doc_of(rid).relative_to(self.root)).replace("\\", "/")}
        RecordGovernance(load_manifest(self.root)).attach(entity, "standards")
        return entity["signoff"]

    def write_baseline_file(self, records):
        path = self.root / "register/baseline.v1.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"format": "governance-baseline/1", "records": records}), encoding="utf-8")

    def gate_codes(self, rid):
        from docs_studio_publish.authoring.corpus import load_config as load_build_config, parse_sources
        from docs_studio_publish.lifecycle import GovernancePolicy
        from docs_studio_publish.quality import evaluate_model_quality

        cfg = load_build_config(self.root)
        report = evaluate_model_quality(parse_sources(self.root, cfg), GovernancePolicy.from_mapping(cfg.get("governance")))
        return {f.code for f in report.errors if f.entity_id == rid}

    def test_adopt_accepts_a_baseline_record_that_was_proposed(self):
        self.use_mapped_rules()
        self.set_status("AI-07", "Draft", "Proposed")
        signoff_report(self.root, "baseline")
        self.assertEqual(self.state()["kinds"], ["adoption_review", "editorial"])
        make_adoptable(self.root, self.doc)
        self.record(adopt=True, reference="ARB-2026-12 item 4")
        self.assertEqual(self.state()["kinds"], ["adoption_review", "board", "editorial"])

    def test_adopt_refuses_a_baseline_record_that_was_a_draft(self):
        self.use_mapped_rules()
        signoff_report(self.root, "baseline")                      # AI-07 reads Draft
        self.assertEqual(self.state()["kinds"], [])
        refused = signoff_report(self.root, "record", "AI-07", adopt=True, **dict(self.ARGS, reference="ARB-2026-12 item 4"))
        self.assertEqual(refused["exit_code"], 1)
        self.assertIn("not the text its submission", refused["report"][-1])

    def test_a_baseline_draft_raised_to_adopted_by_hand_is_not_covered(self):
        signoff_report(self.root, "baseline")
        self.set_status("AI-01", "Draft", "Adopted")
        state = self.state_of("AI-01")
        self.assertTrue(state["baseline"])
        self.assertEqual(state["kinds"], [])
        self.assertIn("adopted_signoff_missing", self.gate_codes("AI-01"))

    def test_a_rejection_on_baseline_text_ends_that_kinds_cover(self):
        digest = prepare(self.root, TODAY).digests["AI-07"]
        self.write_baseline_file({"AI-07": {"sha256": digest, "status": "Adopted"}})
        self.assertEqual(self.state()["kinds"], ["board"])
        self.record(kind="board", decision="rejected")
        self.assertEqual(self.state()["kinds"], [])

    def test_a_minor_signoff_carries_nothing_once_the_requirements_moved(self):   # Ruling R8
        self.record(kind="board")
        old_full, old_req = self.fingerprints("AI-07")
        self.edit("validated before it is used", "checked before it is used")   # a statement: requirements move
        self.assertNotEqual(self.fingerprints("AI-07")[1], old_req)
        self.write_signoff(kind="minor", amends=old_full, requirements_sha256=old_req)   # written by hand
        self.assertEqual(prepare(self.root, TODAY).signoffs.problems, [])
        self.assertNotIn("board", self.state()["kinds"])
        self.set_status("AI-07", "Draft", "Adopted")
        self.assertIn("adopted_signoff_missing", self.gate_codes("AI-07"))

    def use_rules(self, block):
        yaml = self.root / "governance.yaml"
        text, n = re.subn(r"(?m)^approval:\n(?:  .*\n)+", block, yaml.read_text(encoding="utf-8"))
        self.assertEqual(n, 1)
        yaml.write_text(text, encoding="utf-8")

    def test_a_baselined_deprecated_record_is_held_to_the_adopted_rule(self):   # Ruling R9
        self.use_rules("approval:\n  require: [Adopted]\n")
        self.set_status("AI-07", "Draft", "Deprecated")
        self.assertEqual(signoff_report(self.root, "baseline")["exit_code"], 0)
        self.assertEqual(self.state()["kinds"], ["board"])
        self.assertNotIn("adopted_signoff_missing", self.gate_codes("AI-07"))

    def test_a_malformed_baseline_fails_the_quality_gate(self):   # Ruling R10
        from docs_studio_publish.governance.board import record_errors

        path = self.root / "register/baseline.v1.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"format": "other", "records": {}}), encoding="utf-8")
        found = [f for f in record_errors(self.root) if f.code == "signoff_register_invalid"]
        self.assertEqual(len(found), 1)
        self.assertIn("register/baseline.v1.json", found[0].message)

    def test_a_draft_baseline_entry_says_it_covers_nothing(self):   # Ruling R11, B2
        signoff_report(self.root, "baseline")                      # AI-07 reads Draft
        line = signoff_report(self.root, "list", "AI-07")["report"][0]
        self.assertIn("baselined as Draft; covers no sign-off", line)
        self.assertNotIn("exempt", line)
        listing = signoff_report(self.root, "list")["report"]
        self.assertFalse([l for l in listing if "approved before this register" in l], listing)
        self.assertTrue([l for l in listing if "covering no sign-off" in l], listing)

    def test_a_covering_baseline_entry_names_its_kinds(self):   # Ruling R11, B2
        digest = prepare(self.root, TODAY).digests["AI-07"]
        self.write_baseline_file({"AI-07": {"sha256": digest, "status": "Adopted"}})
        line = signoff_report(self.root, "list", "AI-07")["report"][0]
        self.assertIn("baselined as Adopted", line)
        self.assertIn("covers board", line)

    def test_a_chain_of_two_minor_signoffs_carries_the_original_approvals(self):   # Ruling R11, B4
        self.record(kind="editorial", at="2026-01-01T00:00:00Z")
        self.record(kind="board", at="2026-01-01T00:00:01Z")
        first = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("owner: InfoSec", "owner: Security Architecture")
        self.record(kind="minor", amends=first, reference="minor 1", at="2026-01-01T00:00:02Z")
        second = prepare(self.root, TODAY).digests["AI-07"]
        self.edit("### 2.2 Practical Examples\n\n", "### 2.2 Practical Examples\n\nA new example.\n\n")
        self.record(kind="minor", amends=second, reference="minor 2", at="2026-01-01T00:00:03Z")
        state = self.state()
        self.assertEqual(state["state"], "approved")
        self.assertEqual(state["kinds"], ["board", "editorial", "minor"])

    def signoff_files(self):
        folder = self.root / "register/signoffs"
        return sorted(p.name for p in folder.glob("*.json")) if folder.is_dir() else []

    def test_a_refused_adopt_writes_no_signoff_and_keeps_the_status(self):   # Ruling R11, B4
        self.use_mapped_rules()
        self.record(kind="editorial", reference="SUB-12")
        self.record(kind="adoption_review", reference="SUB-12")
        files, text = self.signoff_files(), self.doc.read_bytes()
        refused = signoff_report(self.root, "record", "AI-07", adopt=True, **dict(self.ARGS, reference="SUB-99"))
        self.assertEqual(refused["exit_code"], 1)
        self.assertEqual(self.signoff_files(), files)
        self.assertEqual(self.doc.read_bytes(), text)

    def test_adopt_goes_only_with_a_board_signoff(self):   # Ruling R11, B5
        old = prepare(self.root, TODAY).digests["AI-07"]
        for kind, extra in (("editorial", {}), ("adoption_review", {}), ("minor", {"amends": old})):
            with self.subTest(kind=kind):
                report = signoff_report(self.root, "record", "AI-07", adopt=True, kind=kind, **dict(self.ARGS, **extra))
                self.assertEqual(report["exit_code"], 2)
                self.assertIn("--adopt goes with a board sign-off", report["report"][-1])
        self.assertEqual(self.signoff_files(), [])
        self.assertIn("\nstatus: Draft\n", self.doc.read_text(encoding="utf-8"))

    def test_framework_references_count_as_derived_only_with_a_catalog(self):   # Ruling R11, B8
        lead = "External frameworks and standards this requirement is derived from.\n\n"
        self.record()
        self.edit(lead, lead + "- **HAND-1** typed by hand\n")
        self.assertEqual(self.state()["state"], "approved")             # the catalog writes section 5.1
        shutil.rmtree(self.root / "register")
        (self.root / "reference/governance_references.v1.csv").unlink()
        self.record()
        self.edit(lead, lead + "- **HAND-2** typed by hand\n")
        self.assertEqual(self.state()["state"], "stale")                # without one, section 5.1 is authored

    def test_a_revoked_approval_on_baseline_text_ends_that_kinds_cover(self):   # Ruling R11, B9
        digest = prepare(self.root, TODAY).digests["AI-07"]
        self.write_baseline_file({"AI-07": {"sha256": digest, "status": "Adopted"}})
        self.record(kind="board")
        sid = json.loads(next((self.root / "register/signoffs").glob("*.json")).read_text(encoding="utf-8"))["id"]
        self.assertEqual(signoff_report(self.root, "revoke", sid, by="Chair", reason="withdrawn")["exit_code"], 0)
        state = self.state()
        self.assertEqual(state["kinds"], [])
        self.assertEqual(state["state"], "revoked")

    def test_adopt_under_the_list_form_needs_no_adoption_review(self):
        make_adoptable(self.root, self.doc)
        self.record(adopt=True)   # the copy's governance.yaml keeps require: [Adopted, Deprecated]

    def adopt_refused(self, **options):
        """What `--adopt` says when it refuses, having written nothing."""
        index = self.root / "index/governance.v1.json"
        before = self.signoff_files(), self.doc.read_bytes(), index.read_bytes()
        report = signoff_report(self.root, "record", "AI-07", adopt=True, **dict(self.ARGS, **options))
        self.assertEqual(report["exit_code"], 1, report["report"])
        self.assertEqual((self.signoff_files(), self.doc.read_bytes(), index.read_bytes()), before)
        return report["report"][-1]

    def test_adopt_refuses_a_record_the_build_would_refuse_in_force(self):
        """The first adoption, of a record not in force yet: the repository as
        shipped names no organization, and AI-07 states no review dates."""
        said = self.adopt_refused()
        self.assertIn("still names its organization <YOUR_ORG>", said)
        self.assertIn("states no effective date or next review date", said)

    def test_a_board_decision_without_adopt_is_not_held_to_the_adoption_bar(self):
        self.record()
        self.assertIn("\nstatus: Draft\n", self.doc.read_text(encoding="utf-8"))

    def test_what_adopt_accepts_the_quality_gate_accepts(self):
        make_adoptable(self.root, self.doc)
        self.record(adopt=True)
        self.assertEqual(self.gate_codes("AI-07"), set())

    def test_adopt_refuses_while_another_required_kind_is_missing(self):
        self.use_mapped_rules()
        make_adoptable(self.root, self.doc)
        self.record(kind="adoption_review", reference="SUB-12")
        self.assertIn("missing: editorial", self.adopt_refused(reference="SUB-12"))
        self.record(kind="editorial", reference="SUB-12")
        self.record(adopt=True, reference="SUB-12")
        self.assertEqual(self.gate_codes("AI-07"), set())

    def test_adopting_a_record_in_force_again_names_each_gap_once(self):
        self.set_status("AI-07", "Draft", "Adopted")
        self.assertEqual(self.adopt_refused().count("states no effective date"), 1)

    def test_a_malformed_baseline_is_reported_and_exempts_nothing(self):
        digest = prepare(self.root, TODAY).digests["AI-07"]
        good = {"sha256": digest, "status": "Adopted"}
        path = self.root / "register/baseline.v1.json"
        bad_files = (
            "{not json",
            json.dumps({"format": "other", "records": {"AI-07": good}}),
            json.dumps({"format": "governance-baseline/1", "records": {"AI-07": digest}}),
            json.dumps({"format": "governance-baseline/1", "records": {"AI-07": good, "AI-01": {"sha256": "xyz", "status": "Draft"}}}),
            json.dumps({"format": "governance-baseline/1", "records": {"AI-07": good, "AI-01": {"sha256": digest, "status": "Bogus"}}}),
        )
        for bad in bad_files:
            with self.subTest(bad=bad[:60]):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(bad, encoding="utf-8")
                listing = signoff_report(self.root, "list", "AI-07")
                self.assertEqual(listing["exit_code"], 1)
                state = self.state()
                self.assertFalse(state.get("baseline", False))
                self.assertEqual(state.get("kinds", []), [])
        self.write_baseline_file({"NOPE-01": {"sha256": "0" * 64, "status": "Draft"}})
        self.assertTrue(any("NOPE-01" in line for line in signoff_report(self.root, "list")["report"]))


class FingerprintInputsTest(unittest.TestCase):
    """What the two fingerprints fall back to, and what they take as derived."""

    TEXT = ("# T-01\n\n## 1. Standard Statements\n\n- R01 (must): Something must be true.\n\n## 2. Purpose\n\nWhy.\n\n"
            "### 5.1 Framework References\n\n" + REFERENCES_LEAD + "\n\n- **HAND-1** typed by hand\n\n"
            "#### 5.2.1 Derived from Principles\n\n- P-01\n\n#### 5.2.2 Related Standard\n\nTyped by hand.\n\n"
            "#### 5.2.3 Satisfied by Patterns\n\nNone.\n")

    def record(self, **meta):
        return Record(kind="standard", id="T-01", title="T", path="t.md", source=Path("t.md"),
                      meta=dict({"severity": "high"}, **meta))

    def test_empty_requirements_parts_take_the_full_text(self):   # Ruling R11, B7
        record = self.record()
        self.assertEqual(requirements_digest(record, self.TEXT, RequirementParts()), approval_digest(record, self.TEXT))

    def test_requirements_with_no_configured_section_found_take_the_full_text(self):   # Ruling R11, B7
        record = self.record()
        lost = RequirementParts(sections=("Nowhere To Be Found",), fields=("severity",))
        self.assertEqual(requirements_digest(record, self.TEXT, lost), approval_digest(record, self.TEXT))
        found = RequirementParts(sections=("Standard Statements", "Nowhere To Be Found"), fields=("severity",))
        self.assertNotEqual(requirements_digest(record, self.TEXT, found), approval_digest(record, self.TEXT))

    def test_related_standards_are_derived_only_when_the_record_names_them(self):   # Ruling R11, B8
        edited = self.TEXT.replace("Typed by hand.", "Retyped by hand.")
        bare = self.record()
        self.assertNotEqual(approval_digest(bare, self.TEXT), approval_digest(bare, edited))
        named = self.record(related_standards=["SEC-02"])
        self.assertEqual(approval_digest(named, self.TEXT), approval_digest(named, edited))

    def test_framework_references_are_derived_only_with_a_catalog(self):   # Ruling R11, B8
        edited = self.TEXT.replace("HAND-1", "HAND-2")
        record = self.record()
        self.assertNotEqual(approval_digest(record, self.TEXT), approval_digest(record, edited))
        self.assertEqual(approval_digest(record, self.TEXT, catalog=True), approval_digest(record, edited, catalog=True))
        parts = RequirementParts(sections=("Standard Statements",), fields=("severity",))
        self.assertEqual(requirements_digest(record, self.TEXT, parts, catalog=True),
                         requirements_digest(record, edited, parts, catalog=True))


if __name__ == "__main__":
    unittest.main()
