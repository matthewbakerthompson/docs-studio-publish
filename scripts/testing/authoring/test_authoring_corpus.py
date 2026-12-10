"""Tests for what the authoring surface shows: roots, containment, projection, prose.

The projection assertions run against the real corpus rather than a fixture,
because the claim worth guarding is that this surface reports the same thing the
build and the quality gate report about the content that actually ships. Two of
them are equality assertions against the library functions themselves --
`entity_adoption_gaps` for the blockers, `GovernancePolicy` for the vocabulary --
so a second opinion cannot appear here without a test failing.
"""

import hashlib
import json
import tempfile
import sys
import unittest
from pathlib import Path

from docs_studio_publish.authoring.corpus import (
    SOURCE_MODEL,
    SOURCE_PARSED,
    is_protected_branch,
    load_config,
    load_projection,
    parse_sources,
)
from docs_studio_publish.authoring.documents import read_document
from docs_studio_publish.authoring.markdown import render_markdown
from docs_studio_publish.authoring.roots import ROOTS, resolve_repo_path
from docs_studio_publish.lifecycle import GovernancePolicy
from docs_studio_publish.quality import entity_adoption_gaps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import corpus_root, missing_root, require_corpus  # noqa: E402

# The governance repository's content, on a private copy (governance_corpus).
REPO_ROOT = corpus_root() or missing_root()


def setUpModule():
    require_corpus()

# Keys left out of the browsable roots, or deferred. Named here so that adding one
# back is a decision someone takes against a failing test rather than a line in
# a mapping nobody re-reads.
NOT_BROWSABLE = (
    "legacy_standards",
    "ea_reference",
    "enterprise_policies",
    "enterprise_procedures",
    "enterprise_standards",
    "enterprise_guidelines",
    "enterprise_work_instructions",
    "enterprise_templates",
    "doc_system",
    "chunk_library",
    "single_source_export_templates",
    "single_source_templates",
    "single_source_fragments",
)


class RootsTest(unittest.TestCase):
    def test_seventeen_roots_with_unique_keys(self):
        keys = [root.key for root in ROOTS]
        self.assertEqual(len(keys), 17)
        self.assertEqual(len(set(keys)), len(keys))

    def test_every_root_directory_exists(self):
        for root in ROOTS:
            with self.subTest(root=root.key):
                self.assertTrue(
                    root.directory(REPO_ROOT).is_dir(),
                    f"{root.path} is declared browsable and is not a directory",
                )

    def test_dropped_and_deferred_roots_are_absent(self):
        keys = {root.key for root in ROOTS}
        for key in NOT_BROWSABLE:
            with self.subTest(key=key):
                self.assertNotIn(key, keys)

    def test_presentation_paths_are_unreachable(self):
        """The presentation files stay out of reach, as a test rather than a consequence.

        Every file in `DEFAULT_PRESENTATION_PATHS` decides the appearance of
        every published document. None is under a browsable root, so containment
        already refuses them -- this asserts it stays that way if someone extends
        the mapping.
        """
        from docs_studio_publish.fingerprint import DEFAULT_PRESENTATION_PATHS

        for relative in DEFAULT_PRESENTATION_PATHS:
            with self.subTest(path=relative):
                self.assertIsNone(resolve_repo_path(REPO_ROOT, relative))


class ContainmentTest(unittest.TestCase):
    """The cases the audit could only reason about, resolved against a real tree."""

    def setUp(self):
        self.inside = next(
            (REPO_ROOT / "standards/application").glob("APP-01*.md")
        )
        self.relative = str(self.inside.relative_to(REPO_ROOT)).replace("\\", "/")

    def test_accepts_a_path_inside_a_root(self):
        self.assertEqual(resolve_repo_path(REPO_ROOT, self.relative), self.inside.resolve())

    def test_accepts_the_backslash_spelling(self):
        self.assertEqual(
            resolve_repo_path(REPO_ROOT, self.relative.replace("/", "\\")),
            self.inside.resolve(),
        )

    def test_refuses_traversal_out_of_a_root(self):
        escape = "standards/../README.md"
        self.assertTrue((REPO_ROOT / "README.md").is_file())
        self.assertIsNone(resolve_repo_path(REPO_ROOT, escape))

    def test_refuses_absolute_and_drive_and_unc_paths(self):
        for candidate in (
            "/etc/passwd.md",
            "C:\\Windows\\System32\\note.md",
            "//server/share/note.md",
            "\\\\server\\share\\note.md",
            "file:standards/x.md",
        ):
            with self.subTest(candidate=candidate):
                self.assertIsNone(resolve_repo_path(REPO_ROOT, candidate))

    def test_refuses_a_root_directory_itself(self):
        self.assertIsNone(resolve_repo_path(REPO_ROOT, "standards"))

    def test_refuses_a_non_markdown_file_inside_a_root(self):
        registry = "chunks/registry/chunk_registry.v1.json"
        self.assertTrue((REPO_ROOT / registry).is_file())
        self.assertIsNone(resolve_repo_path(REPO_ROOT, registry))

    def test_refuses_empty_and_whitespace(self):
        for candidate in ("", "   ", None):
            with self.subTest(candidate=candidate):
                self.assertIsNone(resolve_repo_path(REPO_ROOT, candidate))

    def test_refuses_a_symlink_that_escapes_its_root(self):
        """Resolution happens before containment, which is what catches this."""
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp)
            root = fake / "standards"
            root.mkdir(parents=True)
            secret = fake / "outside.md"
            secret.write_text("outside the roots", encoding="utf-8")
            link = root / "link.md"
            try:
                link.symlink_to(secret)
            except (OSError, NotImplementedError):
                self.skipTest("this platform did not permit creating a symlink")
            self.assertIsNone(
                resolve_repo_path(fake, "standards/link.md")
            )


class MarkdownTest(unittest.TestCase):
    def test_authored_html_is_escaped_not_passed_through(self):
        html = render_markdown("Text with <script>alert(1)</script> inside.")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_headings_carry_an_anchor_id(self):
        self.assertIn(
            '<h2 id="standard-statements">', render_markdown("## Standard Statements\n")
        )

    def test_lists_nest_and_close(self):
        html = render_markdown("- one\n  - nested\n- two\n\n1. first\n2. second\n")
        self.assertEqual(html.count("<ul>"), 2)
        self.assertEqual(html.count("</ul>"), 2)
        self.assertIn("nested", html)
        self.assertEqual(html.count("<ol>"), 1)
        self.assertIn("second", html)

    def test_tables_render_with_alignment(self):
        html = render_markdown(
            "| Principle | Domain |\n| --- | ---: |\n| BSA-04 | Business |\n"
        )
        self.assertIn("<table>", html)
        self.assertIn("<th>Principle</th>", html)
        self.assertIn('<td class="align-right">Business</td>', html)

    def test_fenced_code_is_escaped_and_mermaid_is_named(self):
        code = render_markdown("```json\n{\"a\": \"<b>\"}\n```\n")
        self.assertIn("&lt;b&gt;", code)
        self.assertIn("<pre", code)

        diagram = render_markdown("```mermaid\ngraph TD\nA-->B\n```\n")
        self.assertIn('class="diagram"', diagram)
        self.assertIn("Rendered as a figure in the published exports", diagram)

    def test_links_and_images_never_become_a_request(self):
        """The CSP would block these anyway. Belt and braces, since a `<img
        src>` in a governance document is also an authoring mistake worth
        seeing rather than a hole worth hiding."""
        image = render_markdown("![a chart](https://example.invalid/chart.png)\n")
        self.assertNotIn("<img", image)
        self.assertIn("figure:", image)

        script = render_markdown("[click](javascript:alert(1))\n")
        self.assertNotIn("<a href", script)
        self.assertIn("link-refused", script)

        relative = render_markdown("See [APP-02](./APP-02_x.v1.md).\n")
        self.assertNotIn("<a href", relative)
        self.assertIn("link-path", relative)

        external = render_markdown("[spec](https://example.invalid/spec)\n")
        self.assertIn('rel="noreferrer noopener"', external)

    def test_inline_spans_respect_field_names_and_code(self):
        fields = render_markdown("Presence check on systems.owner_org_id and data_owner_id.\n")
        self.assertNotIn("<em>", fields)
        self.assertIn("owner_org_id", fields)

        span = render_markdown("Use `a*b*c` verbatim.\n")
        self.assertIn("<code>a*b*c</code>", span)
        self.assertNotIn("<em>", span)

        quote = render_markdown("> **Compliant Example:** it works.\n")
        self.assertIn("<blockquote>", quote)
        self.assertIn("<strong>Compliant Example:</strong>", quote)


class ProjectionTest(unittest.TestCase):
    # Pointed at a path no build writes, so these assertions always exercise the
    # parse-the-working-tree branch. Which branch ran otherwise depends on
    # whether anyone has built in this checkout, and a test whose subject
    # changes with the state of `artifacts/` is not a test.
    ABSENT_MODEL = REPO_ROOT / "artifacts" / "authoring-tests-no-such-build" / "model.v1.json"

    @classmethod
    def setUpClass(cls):
        cls.config = load_config(REPO_ROOT)
        cls.policy = GovernancePolicy.from_mapping(cls.config.get("governance"))
        cls.projection = load_projection(
            REPO_ROOT,
            config=cls.config,
            model_path=cls.ABSENT_MODEL,
            include_repository=False,
        )

    def test_the_corpus_is_read_and_counted(self):
        self.assertGreater(self.projection.counts["standards"], 90)
        self.assertGreater(len(self.projection.entries), 100)

    def test_every_file_is_listed_once(self):
        paths = [entry["path"] for entry in self.projection.entries]
        self.assertEqual(len(paths), len(set(paths)))

    def test_root_counts_agree_with_the_entries_under_that_root(self):
        for root in self.projection.roots:
            with self.subTest(root=root["key"]):
                counted = sum(
                    1
                    for entry in self.projection.entries
                    if entry["path"].startswith(f"{root['path']}/")
                )
                self.assertEqual(root["count"], counted)
                self.assertGreater(counted, 0)

    def test_both_the_governed_and_the_declared_status_are_carried(self):
        """The status translation, invisible elsewhere, made visible here."""
        translated = [
            entry
            for entry in self.projection.entries
            if entry["status_declared"] and entry["status_declared"] != entry["status"]
        ]
        self.assertTrue(translated, "no entity showed a translated status")
        for entry in translated:
            with self.subTest(entity=entry["id"]):
                self.assertIn(entry["status"], self.policy.statuses)
                self.assertNotIn(entry["status_declared"], self.policy.statuses)

    def test_gaps_are_exactly_what_entity_adoption_gaps_reports(self):
        """The join is `quality.entity_adoption_gaps`, not a second one here."""
        model = parse_sources(REPO_ROOT, self.config)
        expected = {
            row["source_path"]: row["reasons"]
            for row in entity_adoption_gaps(model, self.policy)
            if row["source_path"]
        }
        self.assertTrue(expected)
        seen = 0
        for entry in self.projection.entries:
            if entry["kind"] != "entity" or entry["path"] not in expected:
                continue
            seen += 1
            with self.subTest(path=entry["path"]):
                self.assertEqual(entry["gaps"], expected[entry["path"]])
                self.assertEqual(entry["gap_count"], len(expected[entry["path"]]))
        self.assertEqual(seen, len(expected))

    def test_files_the_model_does_not_carry_are_labelled_as_documents(self):
        documents = [entry for entry in self.projection.entries if entry["kind"] == "document"]
        self.assertTrue(documents, "the chunk tree and the domain narratives went missing")
        for entry in documents:
            self.assertEqual(entry["gap_count"], 0)
            self.assertTrue(entry["title"])

    def test_the_status_filter_vocabulary_comes_from_the_policy(self):
        self.assertEqual(self.projection.policy["statuses"], list(self.policy.statuses))
        self.assertEqual(
            set(self.projection.status_tones), set(self.policy.statuses)
        )
        self.assertEqual(
            self.projection.status_tones[self.policy.adopted_status], "adopted"
        )

    def test_the_adoption_position_is_carried_for_the_overview(self):
        adoption = self.projection.adoption
        self.assertIn("blocker_codes", adoption)
        self.assertIn("ready_to_adopt", adoption)
        self.assertIn("standards", adoption["collections"])

    def test_a_missing_build_artifact_is_reported_rather_than_hidden(self):
        self.assertEqual(self.projection.source, SOURCE_PARSED)
        self.assertTrue(self.projection.notes)
        self.assertIn("gitignored", " ".join(self.projection.notes))

    def test_a_build_artifact_is_preferred_when_present(self):
        model = parse_sources(REPO_ROOT, self.config)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.v1.json"
            path.write_text(
                json.dumps({**model, "schema_version": "3.0.0", "generated_at": "now"}),
                encoding="utf-8",
            )
            projection = load_projection(
                REPO_ROOT, config=self.config, model_path=path, include_repository=False
            )
        self.assertEqual(projection.source, SOURCE_MODEL)
        self.assertEqual(projection.generated_at, "now")
        self.assertIn("schema 3.0.0", projection.source_detail)


class DocumentReadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(REPO_ROOT)
        cls.path = str(
            next(
                (REPO_ROOT / "standards/application").glob("APP-01*.md")
            ).relative_to(REPO_ROOT)
        ).replace("\\", "/")
        cls.document = read_document(REPO_ROOT, cls.path, config=cls.config)

    def test_the_document_is_read_with_the_digest_of_its_bytes(self):
        expected = hashlib.sha256((REPO_ROOT / self.path).read_bytes()).hexdigest()
        self.assertEqual(self.document.sha256, expected)
        self.assertGreater(self.document.line_count, 50)

    def test_directives_are_expanded_for_display(self):
        self.assertTrue(self.document.chunk_ids)
        self.assertNotIn("{{chunk:", self.document.html)
        self.assertNotIn("{{include:", self.document.html)

    def test_a_standalone_directive_carries_its_provenance(self):
        self.assertIn("composed from", self.document.html)
        self.assertIn("chunk:cross.governance.change_history.v1", self.document.html)

    def test_a_directive_inside_a_heading_stays_a_heading(self):
        """`APP-01` line 20 is `# {{chunk:...}}`. Wrapping that directive in
        provenance markers would split the line and leave `#` alone, so the
        document would render with no title at all."""
        self.assertIn("<h1", self.document.html)

    def test_frontmatter_is_a_table_and_not_part_of_the_prose(self):
        keys = [key for key, _ in self.document.frontmatter]
        self.assertIn("standard_id", keys)
        self.assertIn("status", keys)
        self.assertNotIn("standard_id: APP-01", self.document.html)

    def test_a_non_markdown_file_inside_a_root_is_not_readable(self):
        view = read_document(
            REPO_ROOT,
            "chunks/registry/chunk_registry.v1.json",
            config=self.config,
        )
        self.assertIsNone(view, "a non-markdown file must not be readable")

    def test_out_of_scope_paths_are_refused(self):
        self.assertIsNone(read_document(REPO_ROOT, "README.md", config=self.config))


class ProtectedBranchTest(unittest.TestCase):
    def test_the_protected_patterns_match_what_the_plan_names(self):
        for branch in ("main", "master", "release/2026.04"):
            self.assertTrue(is_protected_branch(branch), branch)
        for branch in ("feature/multi-target-publishing", "matt/spike", ""):
            self.assertFalse(is_protected_branch(branch), branch)


if __name__ == "__main__":
    unittest.main()
