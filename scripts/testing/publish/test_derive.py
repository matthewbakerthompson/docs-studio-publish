"""Tests for derived governance text: written from the facts, and refused when stale."""

import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.derive import NO_PATTERN, REFERENCES_LEAD, derive_repository, mask_derived
from docs_studio_publish.governance_repo import load_manifest

MANIFEST = """\
name: Derive test
paths:
  principles: principles
  standards: standards
  patterns: patterns
"""

PRINCIPLE = """\
---
principle_id: {pid}
title: "{title}"
domain: "Security & Risk by Design"
status: Active
---

# {pid}

## 1. Principle Statement

{title}.
"""

STANDARD = """\
---
standard_id: {sid}
title: "{title}"
domain: "Security & Risk Architecture"
status: Active
version: v1.0
owner: InfoSec
derived_principles: [{principles}]
related_standards: [{related}]
supported_by_patterns: "TBD"
---

# {sid}
## 1. Standard Statements

- R01 (must): Something must be true.

## 2. Purpose

### 2.1 Understanding This Standard

This standard exists to operationalize the following architectural principles:

- OLD-01 — A stale title

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

Examples.

## 5. References

#### 5.2.1 Derived from Principles

- OLD-01

#### 5.2.2 Related Standard

{related}

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---
"""

PATTERN = """\
# PAT-901 — Example Pattern (v1)
This is a reference pattern.

---

## Pattern metadata

- **Pattern ID**: `PAT-901`
- **Name**: Example Pattern
- **Status**: Approved

## 3) Standards & principles traceability

**Satisfies standards (IDs)**
- `SEC-01` — A title from some other numbering

**Derived from principles (IDs)**
- `SRD-01` — Not the principle's title

---
"""

NARRATIVE = """\
---
title: "Security Narrative"
---

# Security Narrative

## Standards In This Domain

- `SEC-01` — stale

## Review Lens

- Ask things.
"""


class DeriveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.root = Path(self.tmp.name)
        (root / "governance.yaml").write_text(MANIFEST, encoding="utf-8")
        (root / "principles/security").mkdir(parents=True)
        (root / "principles/security/SRD-01_address_risk_early.v1.md").write_text(
            PRINCIPLE.format(pid="SRD-01", title="Address security and risk early"), encoding="utf-8")
        (root / "standards/security").mkdir(parents=True)
        (root / "standards/security/SEC-01_identity.v1.md").write_text(
            STANDARD.format(sid="SEC-01", title="Identity must be defined", principles="SRD-01", related="SEC-02"),
            encoding="utf-8")
        (root / "standards/security/SEC-02_least_privilege.v1.md").write_text(
            STANDARD.format(sid="SEC-02", title="Least privilege must be enforced", principles="SRD-01", related="SEC-01"),
            encoding="utf-8")
        (root / "standards/security/DOMAIN_security_narrative.v1.md").write_text(NARRATIVE, encoding="utf-8")
        (root / "patterns").mkdir()
        (root / "patterns/PAT-901_example.v1.md").write_text(PATTERN, encoding="utf-8")
        self.manifest = load_manifest(root)

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def test_check_mode_finds_drift_and_writes_nothing(self):
        before = self.read("standards/security/SEC-01_identity.v1.md")
        changes = derive_repository(self.manifest, write=False)
        self.assertTrue(changes)
        self.assertEqual(self.read("standards/security/SEC-01_identity.v1.md"), before)

    def test_a_standard_names_the_patterns_that_satisfy_it(self):
        derive_repository(self.manifest, write=True)
        text = self.read("standards/security/SEC-01_identity.v1.md")
        self.assertIn("- PAT-901 — Example Pattern", text)
        self.assertNotIn(NO_PATTERN, text.split("#### 5.2.3")[1])
        other = self.read("standards/security/SEC-02_least_privilege.v1.md")
        self.assertIn(NO_PATTERN, other, "a standard no pattern satisfies says so")

    def test_principles_and_related_standards_render_with_titles(self):
        derive_repository(self.manifest, write=True)
        text = self.read("standards/security/SEC-01_identity.v1.md")
        self.assertIn("- SRD-01 — Address security and risk early", text)
        self.assertIn("| **SRD-01** | Security & Risk by Design | Address security and risk early |", text)
        self.assertIn("- SEC-02 — Least privilege must be enforced", text)
        self.assertNotIn("OLD-01", text)

    def test_the_restated_frontmatter_key_goes(self):
        derive_repository(self.manifest, write=True)
        self.assertNotIn("supported_by_patterns", self.read("standards/security/SEC-01_identity.v1.md"))

    def test_a_pattern_labels_its_records_with_their_own_titles(self):
        derive_repository(self.manifest, write=True)
        text = self.read("patterns/PAT-901_example.v1.md")
        self.assertIn("- `SEC-01` — Identity must be defined", text)
        self.assertIn("- `SRD-01` — Address security and risk early", text)

    def test_a_narrative_lists_its_standards_and_the_patterns_behind_them(self):
        derive_repository(self.manifest, write=True)
        text = self.read("standards/security/DOMAIN_security_narrative.v1.md")
        self.assertIn("- `SEC-01` — Identity must be defined", text)
        self.assertIn("- `SEC-02` — Least privilege must be enforced", text)
        self.assertIn("## Patterns That Commonly Support This Domain", text)
        self.assertIn("- `PAT-901` — Example Pattern (1 of this domain's 2 standards)", text)
        self.assertLess(text.index("## Patterns That Commonly"), text.index("## Review Lens"))

    def test_a_principle_lists_what_derives_from_it(self):
        path = self.root / "principles/security/SRD-01_address_risk_early.v1.md"
        path.write_text(path.read_text(encoding="utf-8") + (
            "\n## 5. Related Standards\n\n> *Standards derived from this principle will be linked here.*\n"
            "\n## 6. Related Patterns\n\n> *Patterns will be linked here.*\n\n---\n"), encoding="utf-8")
        derive_repository(self.manifest, write=True)
        text = path.read_text(encoding="utf-8")
        self.assertIn("- SEC-01 — Identity must be defined", text)
        self.assertIn("- SEC-02 — Least privilege must be enforced", text)
        self.assertIn("- PAT-901 — Example Pattern", text)
        self.assertNotIn("will be linked here", text)

    def _with_references(self, cited, catalog_rows):
        (self.root / "governance.yaml").write_text(
            MANIFEST + "  references: reference/catalog.csv\n", encoding="utf-8")
        (self.root / "reference").mkdir()
        (self.root / "reference/catalog.csv").write_text(
            "reference_id,framework,section_or_control,summary\n" + "".join(catalog_rows), encoding="utf-8")
        for name in ("SEC-01_identity.v1.md", "SEC-02_least_privilege.v1.md"):
            path = self.root / "standards/security" / name
            text = path.read_text(encoding="utf-8").replace(
                "derived_principles:", f"reference_ids: [{cited}]\nderived_principles:", 1).replace(
                "## 5. References\n", "## 5. References\n\n### 5.1 Governance Framework References\n\n"
                "External frameworks and standards this requirement is derived from.\n\n- **OLD** -- stale\n\n", 1)
            path.write_text(text, encoding="utf-8")
        return load_manifest(self.root)

    def test_framework_references_render_from_the_catalog(self):
        manifest = self._with_references("NIST-IA-5", [
            'NIST-IA-5,NIST,IA-5 Authenticator Management,"Defines authenticators (initialization, revocation)."\n'])
        derive_repository(manifest, write=True)
        text = self.read("standards/security/SEC-01_identity.v1.md")
        self.assertIn("- **NIST-IA-5** (NIST) -- IA-5 Authenticator Management -- "
                      "Defines authenticators (initialization, revocation).", text)
        self.assertNotIn("**OLD**", text)

    def test_a_reference_the_catalog_lacks_is_a_problem(self):
        from docs_studio_publish.derive import reference_problems

        manifest = self._with_references("NIST-IA-5, ISO-NOPE", [
            'NIST-IA-5,NIST,IA-5,"Defines authenticators."\n'])
        problems = reference_problems(manifest)
        self.assertIn("SEC-01 cites ISO-NOPE, which is not in the reference catalog", problems)
        derive_repository(manifest, write=True)
        self.assertIn("**ISO-NOPE** -- not in the reference catalog", self.read("standards/security/SEC-01_identity.v1.md"))

    def test_derive_is_idempotent(self):
        derive_repository(self.manifest, write=True)
        self.assertEqual(derive_repository(self.manifest, write=False), [])

    def test_line_endings_are_kept(self):
        path = self.root / "standards/security/SEC-01_identity.v1.md"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        derive_repository(self.manifest, write=True)
        data = path.read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""), "no bare LF after rewriting a CRLF file")


class MaskDerivedTest(unittest.TestCase):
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

    def test_masking_a_principle_hides_its_related_sections(self):
        text = ("## 4. Other\n\nKeep.\n\n## 5. Related Standards\n\n- SEC-01 — Old\n\n"
                "## 6. Related Patterns\n\n- PAT-1 — Old\n")
        masked = mask_derived("principle", text)
        self.assertIn("Keep.", masked)
        self.assertNotIn("Old", masked)
        self.assertEqual(masked.count("<derived>"), 2)

    def test_framework_references_are_masked_only_where_a_catalog_writes_them(self):   # derive: facts.references
        text = ("### 5.1 Framework References\n\n" + REFERENCES_LEAD + "\n\n- **HAND-1** typed by hand\n\n"
                "#### 5.2.1 Derived from Principles\n\n- P-01\n")
        self.assertIn("typed by hand", mask_derived("standard", text))
        self.assertNotIn("typed by hand", mask_derived("standard", text, catalog=True))

    def test_related_standards_are_masked_only_where_the_record_names_them(self):   # derive: `related_standards`
        text = STANDARD.format(sid="SEC-01", title="T", principles="SRD-01", related="SEC-02").replace(
            "#### 5.2.2 Related Standard\n\nSEC-02\n", "#### 5.2.2 Related Standard\n\nTyped by hand.\n")
        self.assertEqual(text.count("Typed by hand."), 1)
        self.assertIn("Typed by hand.", mask_derived("standard", text))
        self.assertIn("Typed by hand.", mask_derived("standard", text, meta={"related_standards": []}))
        self.assertNotIn("Typed by hand.", mask_derived("standard", text, meta={"related_standards": ["SEC-02"]}))
        self.assertNotIn("Typed by hand.", mask_derived("standard", text, meta={"related_standards": "SEC-02"}))

    def test_any_other_kind_is_returned_unchanged(self):
        self.assertEqual(mask_derived("document", PATTERN), PATTERN)


if __name__ == "__main__":
    unittest.main()
