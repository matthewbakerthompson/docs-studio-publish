"""Tests for `docs_studio_publish.parsing`, the one parse of the corpus.

Two things are guarded here. The section extractors carry a regression test that
predates the move into the library, because the bug it covers -- an extractor
that asked for `## Standard Statement` while every standard is authored as
`## 1. Standard Statements` -- silently blanked the statement of all 100
standards.

The second is the guarantee the module exists to provide: parsing one file on
its own yields exactly the entity the batch parse produced for it. Anything
holding a single file, an authoring surface or a pre-commit check, depends on
that, and it is the assertion that fails loudly if the single-file and batch
paths ever drift apart.
"""

import sys
import unittest
from pathlib import Path

from docs_studio_publish.parsing import (
    _extract_section,
    _extract_section_items,
    parse_individual_principles,
    parse_individual_standards,
    parse_pattern_file,
    parse_patterns,
    parse_principle_file,
    parse_standard_file,
)

from docs_studio_publish.governance_repo import apply_manifest, load_manifest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import corpus_root  # noqa: E402

# The governance repository's content, on a private copy, and the globs its
# manifest gives the build. None when no governance repository is available,
# in which case only the corpus test below is skipped.
REPO_ROOT = corpus_root()
SOURCE_OF_TRUTH = (
    apply_manifest({}, load_manifest(REPO_ROOT))["source_of_truth"] if REPO_ROOT else {}
)


class StatementExtractionRegressionTest(unittest.TestCase):
    """Guards the bug that silently blanked the statement of every standard.

    Standards are authored as `## 1. Standard Statements` (plural) while the
    extractor asked for the singular form, so every statement resolved to "".
    """

    def test_extracts_plural_numbered_heading(self):
        body = (
            "## 1. Standard Statements\n"
            "- Owner must be populated.\n"
            "- Ownership must stay current.\n"
            "\n"
            "## 2. Purpose\n"
            "Not part of the statement.\n"
        )
        statement = _extract_section(body, "Standard Statement")
        self.assertEqual(
            statement, "Owner must be populated. Ownership must stay current."
        )
        self.assertNotIn("Not part of the statement", statement)

    def test_extracts_singular_numbered_heading(self):
        body = "## 1. Principle Statement\nDecisions must trace to purpose.\n\n## 2. Rationale\nx\n"
        self.assertEqual(
            _extract_section(body, "Principle Statement"),
            "Decisions must trace to purpose.",
        )

    def test_extracts_unnumbered_heading(self):
        body = "## Standard Statements\n- Alpha must hold.\n\n## Purpose\ny\n"
        self.assertEqual(
            _extract_section(body, "Standard Statement"), "Alpha must hold."
        )

    def test_returns_empty_for_absent_heading(self):
        self.assertEqual(
            _extract_section("## 1. Purpose\nnothing here\n", "Standard Statement"),
            "",
        )

    def test_section_items_preserve_individual_requirements(self):
        body = (
            "## 1. Standard Statements\n"
            "- First requirement.\n"
            "- Second requirement.\n"
            "\n"
            "## 2. Purpose\n"
        )
        self.assertEqual(
            _extract_section_items(body, "Standard Statement"),
            ["First requirement.", "Second requirement."],
        )

    def test_section_items_handles_numbered_lists(self):
        body = "## 1. Standard Statements\n1. Alpha.\n2. Beta.\n\n## 2. Purpose\n"
        self.assertEqual(
            _extract_section_items(body, "Standard Statement"),
            ["Alpha.", "Beta."],
        )

    def test_section_items_empty_when_prose_only(self):
        body = "## 1. Standard Statements\nProse without bullets.\n\n## 2. Purpose\n"
        self.assertEqual(_extract_section_items(body, "Standard Statement"), [])
        self.assertEqual(
            _extract_section(body, "Standard Statement"),
            "Prose without bullets.",
        )


@unittest.skipIf(REPO_ROOT is None, "no governance repository to parse; see scripts/testing/governance_corpus.py")
class SingleFileMatchesBatchTest(unittest.TestCase):
    """Parsing one file must equal what the batch parse produced for that file.

    Run over the real corpus rather than a fixture, because the value of the
    assertion is that it holds for the content the build actually publishes.
    """

    def _assert_matches(self, entities, parse_one):
        self.assertTrue(
            entities,
            "the configured glob matched nothing, so this assertion proves nothing",
        )
        for entity in entities:
            with self.subTest(source_path=entity["source_path"]):
                path = REPO_ROOT / entity["source_path"]
                self.assertEqual(parse_one(path, root=REPO_ROOT), entity)

    def test_standards(self):
        self._assert_matches(
            parse_individual_standards(
                SOURCE_OF_TRUTH["standards_individual_glob"], root=REPO_ROOT
            ),
            parse_standard_file,
        )

    def test_principles(self):
        self._assert_matches(
            parse_individual_principles(
                SOURCE_OF_TRUTH["principles_individual_glob"], root=REPO_ROOT
            ),
            parse_principle_file,
        )

    def test_patterns(self):
        self._assert_matches(
            parse_patterns(SOURCE_OF_TRUTH["patterns_glob"], root=REPO_ROOT),
            parse_pattern_file,
        )



class RequirementParsingTest(unittest.TestCase):
    """A statement's requirement id and obligation are authored, not inferred."""

    def test_an_authored_requirement_keeps_its_key_and_obligation(self):
        from docs_studio_publish.parsing import parse_requirements

        out = parse_requirements("SEC-03", ["R07 (should): Credentials must be rotated."])
        self.assertEqual(out, [{"id": "SEC-03-R07", "key": "R07", "obligation": "should",
                                "text": "Credentials must be rotated."}])

    def test_a_statement_without_an_id_keeps_its_text(self):
        from docs_studio_publish.parsing import parse_requirements

        out = parse_requirements("SEC-03", ["Credentials must be rotated."])
        self.assertEqual(out[0]["key"], "")
        self.assertEqual(out[0]["text"], "Credentials must be rotated.")

    def test_a_standard_file_publishes_its_statements_without_their_ids(self):
        import tempfile

        from docs_studio_publish.parsing import parse_standard_file

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEC-03_secrets.v1.md"
            path.write_text(
                "---\nstandard_id: SEC-03\ntitle: Secrets must be managed\n---\n\n"
                "## 1. Standard Statements\n\n- R01 (must): Secrets must not be in code.\n"
                "- R02 (must): Credentials must be rotated.\n\n## 2. Purpose\n\nWhy.\n",
                encoding="utf-8")
            standard = parse_standard_file(path, root=Path(tmp))
        self.assertEqual(standard["statement_items"],
                         ["Secrets must not be in code.", "Credentials must be rotated."])
        self.assertNotIn("R01", standard["statement"])
        self.assertEqual([r["id"] for r in standard["requirements"]], ["SEC-03-R01", "SEC-03-R02"])


if __name__ == "__main__":
    unittest.main()


class PatternSummaryTest(unittest.TestCase):
    """A pattern's summary is its first prose paragraph, not its second block."""

    def test_a_summary_on_the_line_after_the_title_is_found(self):
        import tempfile
        from docs_studio_publish.parsing import parse_pattern_file

        text = (
            "# PAT-901 - Example (v1)\n"
            "This is a **reference pattern** for an example.\n"
            "\n---\n\n"
            "## Pattern metadata\n\n"
            "- **Pattern ID**: `PAT-901`  \n"
            "- **Name**: Example  \n"
            "- **Version**: `v1.0`  \n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PAT-901_example.v1.md"
            path.write_text(text, encoding="utf-8")
            entity = parse_pattern_file(path, root=Path(tmp))
        self.assertEqual(entity["summary"], "This is a **reference pattern** for an example.")
        self.assertEqual(entity["version"], "v1.0", "a value written as code is the value")
