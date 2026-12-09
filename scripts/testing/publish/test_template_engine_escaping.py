"""Variable values reach pandoc as text, not as HTML tags.

`<YOUR_ORG>` is what an organization's name starts as. Substituted unescaped, it
is an unknown HTML tag to pandoc's markdown reader: Document Control's "Source
System: <YOUR_ORG> v1.0" printed as "Source System: v1.0" in every format.
"""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
for extra in (str(REPO_ROOT / "scripts"), str(REPO_ROOT)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from template_engine import TemplateEngine, escape_markup  # noqa: E402

VARIABLES = {
    "system": {"name": "<YOUR_ORG>", "version": "v1.0"},
    "links": {"evidence": "<https://example.invalid/evidence>"},
    "owners": ["<YOUR_ORG> EA", "Board"],
}


class EscapeMarkupTest(unittest.TestCase):
    def test_a_placeholder_tag_becomes_literal_text(self):
        self.assertEqual(escape_markup("<YOUR_ORG> v1.0"), "&lt;YOUR_ORG&gt; v1.0")

    def test_closing_and_empty_tags_are_escaped_too(self):
        self.assertEqual(escape_markup("</b><br/>"), "&lt;/b&gt;&lt;br/&gt;")

    def test_autolinks_are_markdown_and_are_left_alone(self):
        self.assertEqual(escape_markup("<https://x.invalid/a>"), "<https://x.invalid/a>")
        self.assertEqual(escape_markup("<someone@x.invalid>"), "<someone@x.invalid>")

    def test_comparisons_and_ampersands_are_left_alone(self):
        self.assertEqual(escape_markup("a < b > c, R&D"), "a < b > c, R&D")


class EngineEscapesOnlyWhenAskedTest(unittest.TestCase):
    TEXT = "- Source System: {{system.name}} {{system.version}}\n- Owners: {{owners}}\n"

    def test_the_build_engine_escapes_substituted_values(self):
        engine = TemplateEngine(global_config=VARIABLES, escape_values=True)
        text = engine._substitute_variables(self.TEXT, {})
        self.assertIn("Source System: &lt;YOUR_ORG&gt; v1.0", text)
        self.assertIn("Owners: &lt;YOUR_ORG&gt; EA, Board", text)

    def test_foreach_items_are_escaped_too(self):
        engine = TemplateEngine(global_config=VARIABLES, escape_values=True)
        text = engine._resolve_foreach("{{foreach:owners}}- {{_item}}\n{{/foreach}}", {})
        self.assertEqual(text, "- &lt;YOUR_ORG&gt; EA\n- Board\n")

    def test_an_autolink_value_still_links(self):
        engine = TemplateEngine(global_config=VARIABLES, escape_values=True)
        self.assertEqual(
            engine._substitute_variables("{{links.evidence}}", {}),
            "<https://example.invalid/evidence>",
        )

    def test_the_default_engine_writes_values_as_given(self):
        """The authoring preview's renderer escapes every character itself."""
        engine = TemplateEngine(global_config=VARIABLES)
        self.assertIn("Source System: <YOUR_ORG> v1.0", engine._substitute_variables(self.TEXT, {}))

    def test_the_build_constructs_its_engine_with_escaping_on(self):
        source = (REPO_ROOT / "scripts/build_single_source_doc_system.py").read_text(encoding="utf-8")
        self.assertIn("escape_values=True", source)


if __name__ == "__main__":
    unittest.main()
