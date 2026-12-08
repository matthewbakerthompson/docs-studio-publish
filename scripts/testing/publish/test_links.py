from __future__ import annotations

import unittest

from docs_studio_publish.errors import PublishConfigError
from docs_studio_publish.links import LinkTemplates


class LinkTemplatesTest(unittest.TestCase):
    def test_an_absent_block_renders_nothing(self):
        links = LinkTemplates.from_config({})
        self.assertEqual(links.render("source_url_template", path="standards/SEC-03.md"), "")

    def test_placeholders_are_filled(self):
        links = LinkTemplates.from_mapping({
            "source_at_commit_url_template": "https://git.example.test/gov?path=/{path}&version=GC{commit}",
        })
        self.assertEqual(
            links.render("source_at_commit_url_template", path="standards/SEC-03.md", commit="abc1234"),
            "https://git.example.test/gov?path=/standards/SEC-03.md&version=GCabc1234",
        )

    def test_an_unknown_placeholder_is_refused_when_loaded(self):
        with self.assertRaises(PublishConfigError) as raised:
            LinkTemplates.from_mapping({"source_url_template": "https://git.example.test/{branch}/{path}"})
        self.assertIn("branch", str(raised.exception))
        self.assertIn("source_url_template", str(raised.exception))

    def test_an_unknown_key_is_refused(self):
        with self.assertRaises(PublishConfigError):
            LinkTemplates.from_mapping({"source_template": "x"})

    def test_notes_keys_are_ignored(self):
        LinkTemplates.from_mapping({"notes": "anything", "source_url_template_notes": "anything"})

    def test_a_value_the_template_needs_but_is_not_given_is_refused(self):
        links = LinkTemplates.from_mapping({"source_at_commit_url_template": "https://x.example.test/{path}@{commit}"})
        with self.assertRaises(PublishConfigError):
            links.render("source_at_commit_url_template", path="a.md")

    def test_a_path_is_normalized_and_encoded(self):
        links = LinkTemplates.from_mapping({"source_url_template": "https://x.example.test/{path}"})
        self.assertEqual(
            links.render("source_url_template", path="standards\\APP domain\\APP-01.md"),
            "https://x.example.test/standards/APP%20domain/APP-01.md",
        )

    def test_literal_braces_render_as_single_braces(self):
        links = LinkTemplates.from_mapping({"source_url_template": "https://x.example.test/{{raw}}/{path}"})
        self.assertEqual(links.render("source_url_template", path="a.md"), "https://x.example.test/{raw}/a.md")
