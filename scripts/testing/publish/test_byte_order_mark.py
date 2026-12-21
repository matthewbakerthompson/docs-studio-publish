"""A record saved with a UTF-8 byte-order mark reads as the same record without one.

Windows PowerShell 5.1's `Set-Content -Encoding utf8` starts a file with the
bytes EF BB BF, the mark U+FEFF. It says how the file is encoded, not what it
says. A reader that kept it saw a file opening with U+FEFF rather than `---`,
read no frontmatter, and dropped the record: `derive` then rewrote every record
that named it, removing it, while the index still counted it.

What a write does with the mark: it keeps it. A file is written only where its
text changes, and then every byte but the changed text is kept, as its line
endings are. A file nobody edited is not written at all.
"""

import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from docs_studio_publish.authoring import frontmatter as authoring_frontmatter
from docs_studio_publish.derive import derive_repository, load_facts
from docs_studio_publish.governance.board import prepare
from docs_studio_publish.governance.config import load_config
from docs_studio_publish.governance.content import Record, read_corpus
from docs_studio_publish.governance.index import build_index
from docs_studio_publish.governance.signoffs import set_field
from docs_studio_publish.governance_repo import apply_manifest, load_manifest
from docs_studio_publish.parsing import (
    _parse_frontmatter,
    parse_individual_principles,
    parse_individual_standards,
    parse_pattern_file,
    parse_patterns,
    parse_principle_file,
    parse_standard_file,
)

TOOLCHAIN_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import source_root  # noqa: E402

BOM = b"\xef\xbb\xbf"


def build_module():
    """Import the build script, which lives outside the installed package."""
    scripts_dir = TOOLCHAIN_ROOT / "scripts"
    for extra in (str(scripts_dir), str(TOOLCHAIN_ROOT)):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    module_name = "_build_single_source_doc_system_under_test"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, scripts_dir / "build_single_source_doc_system.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def mark(path: Path) -> None:
    """Re-save the file with no change to its text but a mark before it."""
    path.write_bytes(BOM + path.read_bytes())


MANIFEST = """\
name: Mark test
paths:
  principles: principles
  standards: standards
  patterns: patterns
"""

PRINCIPLE = """\
---
principle_id: SRD-01
title: "Address security and risk early"
domain: "Security & Risk by Design"
status: Active
---

# SRD-01

## 1. Principle Statement

Address security and risk early.

## 5. Related Standards

- stale

## 6. Related Patterns

- stale

---
"""

STANDARD = """\
---
standard_id: {sid}
title: "{title}"
domain: "Security & Risk Architecture"
status: Draft
version: v1.0
owner: InfoSec
derived_principles: [SRD-01]
related_standards: [{related}]
---

# {sid}

## 1. Standard Statements

- R01 (must): Something must be true.

## 2. Purpose

### 2.1 Understanding This Standard

This standard exists to operationalize the following architectural principles:

- stale

Teams can accelerate compliance by adopting approved patterns:

- stale

## 5. References

#### 5.2.1 Derived from Principles

- stale

#### 5.2.2 Related Standard

- stale

#### 5.2.3 Satisfied by Patterns

- stale

---
"""

PATTERN = """\
# PAT-901 — Example Pattern (v1)

Moves events between systems without coupling them.

---

## Pattern metadata

- **Pattern ID**: `PAT-901`
- **Name**: Example Pattern
- **Status**: Approved

## 3) Standards & principles traceability

**Satisfies standards (IDs)**
- `SEC-01` — stale

**Derived from principles (IDs)**
- `SRD-01` — stale

---
"""

NARRATIVE = """\
---
title: "Security Narrative"
---

# Security Narrative

## Standards In This Domain

- stale

## Review Lens

- Ask things.
"""

SEC_01 = "standards/security/SEC-01_identity.v1.md"
SEC_02 = "standards/security/SEC-02_least_privilege.v1.md"
SRD_01 = "principles/security/SRD-01_address_risk_early.v1.md"
PAT_901 = "patterns/PAT-901_example.v1.md"


def write_tree(root: Path) -> None:
    files = {
        "governance.yaml": MANIFEST,
        SRD_01: PRINCIPLE,
        SEC_01: STANDARD.format(sid="SEC-01", title="Identity must be defined", related="SEC-02"),
        SEC_02: STANDARD.format(sid="SEC-02", title="Least privilege must be enforced", related="SEC-01"),
        "standards/security/DOMAIN_security_narrative.v1.md": NARRATIVE,
        PAT_901: PATTERN,
    }
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))


class Tree(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "plain"
        self.twin = Path(tmp.name) / "marked"
        write_tree(self.root)
        write_tree(self.twin)


class ParseFrontmatterTest(unittest.TestCase):
    def test_a_marked_record_has_the_same_fields_and_body(self):
        text = STANDARD.format(sid="SEC-01", title="T", related="SEC-02")
        self.assertEqual(_parse_frontmatter("\ufeff" + text), _parse_frontmatter(text))

    def test_a_marked_document_without_frontmatter_has_the_same_body(self):
        self.assertEqual(_parse_frontmatter("\ufeff" + PATTERN), ({}, PATTERN))


class ParsedRecordTest(Tree):
    def assert_same_when_marked(self, parse, rel):
        before = parse(self.root / rel, root=self.root)
        mark(self.root / rel)
        self.assertEqual(parse(self.root / rel, root=self.root), before)

    def test_a_standard(self):
        self.assert_same_when_marked(parse_standard_file, SEC_01)

    def test_a_principle(self):
        self.assert_same_when_marked(parse_principle_file, SRD_01)

    def test_a_pattern_keeps_its_summary(self):
        self.assert_same_when_marked(parse_pattern_file, PAT_901)
        self.assertEqual(parse_pattern_file(self.root / PAT_901, root=self.root)["summary"],
                         "Moves events between systems without coupling them.")


class DeriveTest(Tree):
    def test_a_marked_record_drops_out_of_nothing(self):
        derive_repository(load_manifest(self.root), write=True)
        mark(self.root / SEC_01)
        self.assertEqual(derive_repository(load_manifest(self.root), write=False), [])

    def test_a_marked_file_nobody_edited_is_not_written(self):
        derive_repository(load_manifest(self.root), write=True)
        for rel in (SEC_01, SRD_01, PAT_901):
            mark(self.root / rel)
        before = {rel: (self.root / rel).read_bytes() for rel in (SEC_01, SEC_02, SRD_01, PAT_901)}
        derive_repository(load_manifest(self.root), write=True)
        self.assertEqual({rel: (self.root / rel).read_bytes() for rel in before}, before)

    def test_a_rewrite_keeps_the_mark_and_changes_only_the_derived_text(self):
        for rel in (SEC_01, SRD_01, PAT_901):
            mark(self.twin / rel)
        derive_repository(load_manifest(self.root), write=True)
        derive_repository(load_manifest(self.twin), write=True)
        for rel in (SEC_01, SRD_01, PAT_901):
            with self.subTest(record=rel):
                self.assertEqual((self.twin / rel).read_bytes(), BOM + (self.root / rel).read_bytes())
        self.assertEqual((self.twin / SEC_02).read_bytes(), (self.root / SEC_02).read_bytes())


class AuthoringFrontmatterTest(unittest.TestCase):
    TEXT = STANDARD.format(sid="SEC-01", title="Identity must be defined", related="SEC-02")

    def test_a_marked_record_has_a_frontmatter_block(self):
        block, code, _ = authoring_frontmatter.read("\ufeff" + self.TEXT)
        self.assertEqual(code, "")
        self.assertEqual(block.values, authoring_frontmatter.read(self.TEXT)[0].values)

    def test_an_edit_keeps_the_mark(self):
        plain = authoring_frontmatter.apply_changes(self.TEXT, {"title": "Identity must be owned"})
        marked = authoring_frontmatter.apply_changes("\ufeff" + self.TEXT, {"title": "Identity must be owned"})
        self.assertTrue(plain.ok, plain.detail)
        self.assertEqual(marked.text, "\ufeff" + plain.text)


class SetFieldTest(Tree):
    def record(self, root: Path) -> Record:
        return Record(kind="standard", id="SEC-01", title="Identity must be defined", path=SEC_01,
                      source=root / SEC_01)

    def test_a_marked_record_has_its_status_set_and_keeps_the_mark(self):
        mark(self.twin / SEC_01)
        self.assertEqual(set_field(self.record(self.root), "status", "Adopted"), "Draft")
        self.assertEqual(set_field(self.record(self.twin), "status", "Adopted"), "Draft")
        self.assertEqual((self.twin / SEC_01).read_bytes(), BOM + (self.root / SEC_01).read_bytes())


class TemplateEngineTest(Tree):
    def test_a_marked_record_resolves_as_the_same_record(self):
        TemplateEngine = build_module().TemplateEngine

        for rel in (SEC_01, PAT_901):
            mark(self.twin / rel)
            with self.subTest(record=rel):
                self.assertEqual(TemplateEngine().process_file(self.twin / rel),
                                 TemplateEngine().process_file(self.root / rel))


class PublishedSourceDocumentTest(Tree):
    def published(self, root: Path) -> bytes:
        build = build_module()
        out = root.parent / ("out-" + root.name)
        ctx = build.BuildContext(config={}, out_root=out, model_path=out / "model.json",
                                 html_path=out / "index.html", docs_dir=out / "documents",
                                 sharepoint_dir=out / "package")
        cfg = {"export_profiles": {"include_source_documents": ["patterns"]},
               "source_of_truth": {"patterns_glob": "patterns/PAT-*.md"}}
        with mock.patch.object(build, "ROOT", root):
            (copy,) = build.publish_source_documents(ctx, cfg)
        return copy.read_bytes()

    def test_a_marked_pattern_is_published_as_the_same_document(self):
        mark(self.twin / PAT_901)
        self.assertEqual(self.published(self.twin), self.published(self.root))


ROOT = source_root()


@unittest.skipIf(ROOT is None, "no governance repository; see scripts/testing/governance_corpus.py")
class CorpusTest(unittest.TestCase):
    """APP-01, a principle and a pattern of the real corpus, re-saved with the mark."""

    DATE = "2026-12-19"

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "repo"
        shutil.copytree(ROOT, cls.root, ignore=shutil.ignore_patterns(
            ".git", "artifacts", "node_modules", "__pycache__", ".terrane"))
        cls.marked = [next((cls.root / "standards").rglob("APP-01_*.md")),
                      sorted((cls.root / "principles").rglob("*-01_*.md"))[0],
                      sorted((cls.root / "patterns").glob("PAT-*.md"))[0]]
        cls.before = cls.observe()
        cls.unmarked = {path: path.read_bytes() for path in cls.marked}
        for path in cls.marked:
            mark(path)
        cls.after = cls.observe()

    @classmethod
    def observe(cls) -> dict:
        manifest = load_manifest(cls.root)
        cfg = apply_manifest({}, manifest)["source_of_truth"]
        board = prepare(cls.root, date=cls.DATE)
        return {
            "standards": parse_individual_standards(cfg["standards_individual_glob"], root=cls.root),
            "principles": parse_individual_principles(cfg["principles_individual_glob"], root=cls.root),
            "patterns": parse_patterns(cfg["patterns_glob"], root=cls.root),
            "facts": load_facts(manifest),
            "index": build_index(read_corpus(load_config(cls.root))),
            "digests": board.digests,
            "requirements": board.requirements,
            "derive": derive_repository(manifest, write=False),
        }

    def test_the_model_reads_the_same(self):
        for key in ("standards", "principles", "patterns", "facts"):
            with self.subTest(key):
                self.assertEqual(self.after[key], self.before[key])

    def test_the_index_reads_the_same(self):
        self.assertEqual(self.after["index"], self.before["index"])

    def test_the_approval_fingerprints_are_the_same(self):
        self.assertEqual(self.after["digests"], self.before["digests"])
        self.assertEqual(self.after["requirements"], self.before["requirements"])

    def test_derive_finds_nothing_it_did_not_find_before(self):
        self.assertEqual(self.after["derive"], self.before["derive"])

    def test_derive_rewrites_no_file_nobody_edited(self):
        derive_repository(load_manifest(self.root), write=True)
        for path in self.marked:
            with self.subTest(record=path.name):
                self.assertEqual(path.read_bytes(), BOM + self.unmarked[path])


if __name__ == "__main__":
    unittest.main()
