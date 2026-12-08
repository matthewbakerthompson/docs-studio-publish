"""Tests for the `sharepoint_site` target.

No test here touches the network. Every SharePoint interaction goes through a
recording fake injected on `PublishContext.http_client`, which also lets the
tests assert the *absence* of calls — the property that makes dry-run safe to
run against a production tenant.
"""

import copy
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from docs_studio_publish.errors import (
    MissingSecretError,
    PublishConfigError,
    PublishError,
    SharePointPermissionError,
)
from docs_studio_publish.sharepoint_pages import (
    REQUIRED_APPLICATION_PERMISSION,
    SharePointPagesClient,
)
from docs_studio_publish.targets import PublishContext, describe_targets, get_target
from docs_studio_publish.targets.sharepoint_site import (
    TEXT_WEB_PART_ID,
    SharePointSiteConfig,
    SharePointSiteTarget,
    render_site_pages,
)

from .test_model_and_quality import sample_model

SECRET_ENV = "SHAREPOINT_CLIENT_SECRET"

LIVE_CONFIG = {
    "tenant_id": "11111111-1111-1111-1111-111111111111",
    "client_id": "22222222-2222-2222-2222-222222222222",
    "site_url": "https://example.sharepoint.com/sites/governance",
    "site_title": "Test Governance",
    "classification_label": "Internal",
}

# Every element the renderer is allowed to emit. Deliberately small: modern
# SharePoint sanitizes text web part HTML and publishes no allowlist, so the
# renderer sticks to elements practitioners report surviving. A new element
# appearing here should be a deliberate decision, not a drive-by addition.
ALLOWED_TAGS = {
    "a",
    "blockquote",
    "br",
    "col",
    "colgroup",
    "em",
    "h2",
    "h3",
    "hr",
    "li",
    "ol",
    "p",
    "strong",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "ul",
}


def write_model(directory: Path, model=None) -> Path:
    path = directory / "model.v1.json"
    path.write_text(json.dumps(model or sample_model()), encoding="utf-8")
    return path


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("response has no JSON body")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeGraph:
    """A Microsoft Graph stand-in that records everything it is asked to do.

    `responses` overrides the reply for a named operation, which is how the
    permission, throttling, and outage cases are exercised.
    """

    SITE_ID = "site-abc"

    def __init__(self, *, existing=(), responses=None, list_pages_in_chunks=False):
        self.existing = [dict(entry) for entry in existing]
        self.responses = dict(responses or {})
        self.list_pages_in_chunks = list_pages_in_chunks
        self.calls = []
        self.created = []
        self.updated = []
        self.published = []
        self._list_calls = 0
        self._next_id = 0

    # -- transport ---------------------------------------------------------

    def get(self, url, **kwargs):
        if "/pages" in url:
            return self._record("list", url, self._list(url))
        return self._record(
            "resolve_site", url, FakeResponse(200, {"id": self.SITE_ID})
        )

    def post(self, url, **kwargs):
        if url.endswith("/oauth2/v2.0/token"):
            return self._record("token", url, FakeResponse(200, {"access_token": "t0k"}))
        if url.endswith("/publish"):
            return self._record("publish", url, self._publish(url))
        if url.endswith("/pages"):
            return self._record("create", url, self._create(kwargs.get("json") or {}))
        raise AssertionError(f"unexpected POST {url}")

    def patch(self, url, **kwargs):
        return self._record("update", url, self._update(url, kwargs.get("json") or {}))

    # -- behaviour ---------------------------------------------------------

    def _record(self, operation, url, response):
        self.calls.append((operation, url))
        override = self.responses.get(operation)
        if override is None:
            return response
        if isinstance(override, list):
            # A list lets a test script a sequence, e.g. 429 then success.
            return override.pop(0) if override else response
        return override

    def _list(self, url):
        self._list_calls += 1
        if not self.list_pages_in_chunks:
            return FakeResponse(200, {"value": [self._entry(e) for e in self.existing]})
        if self._list_calls == 1:
            return FakeResponse(
                200,
                {
                    "value": [self._entry(self.existing[0])] if self.existing else [],
                    "@odata.nextLink": url + "&skip=1",
                },
            )
        return FakeResponse(
            200, {"value": [self._entry(e) for e in self.existing[1:]]}
        )

    def _entry(self, entry):
        return {
            "id": entry["id"],
            "name": entry["name"],
            "title": entry.get("title", ""),
            "webUrl": f"https://example.sharepoint.com/sites/governance/SitePages/{entry['name']}",
            "publishingState": {"level": entry.get("level", "published")},
        }

    def _create(self, body):
        self._next_id += 1
        page_id = f"new-{self._next_id}"
        self.created.append(body)
        self.existing.append({"id": page_id, "name": body.get("name", "")})
        return FakeResponse(
            201,
            {
                "id": page_id,
                "name": body.get("name", ""),
                "webUrl": f"https://example.sharepoint.com/sites/governance/SitePages/{body.get('name', '')}",
                "publishingState": {"level": "checkout"},
            },
        )

    def _update(self, url, body):
        page_id = url.split("/pages/")[1].split("/")[0]
        self.updated.append((page_id, body))
        return FakeResponse(
            200,
            {"id": page_id, "publishingState": {"level": "draft"}},
        )

    def _publish(self, url):
        self.published.append(url.split("/pages/")[1].split("/")[0])
        return FakeResponse(204)

    # -- assertions helpers ------------------------------------------------

    def operations(self):
        return [operation for operation, _ in self.calls]

    def write_operations(self):
        return [op for op in self.operations() if op in ("create", "update", "publish")]


class RenderBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model_path = write_model(self.root)

    def context(self, config=None, http_client=None, model_path=None):
        return PublishContext(
            target_config=config if config is not None else dict(LIVE_CONFIG),
            model_path=model_path or self.model_path,
            http_client=http_client,
        )

    def render(self, overrides=None, model=None):
        config = SharePointSiteConfig.from_mapping({**LIVE_CONFIG, **(overrides or {})})
        pages, summary = render_site_pages(model or sample_model(), config)
        return config, pages, summary


class RegistrationTest(RenderBase):
    def test_target_is_registered_and_declares_its_needs(self):
        described = {entry["name"]: entry for entry in describe_targets()}
        self.assertIn("sharepoint_site", described)
        self.assertTrue(described["sharepoint_site"]["requires_network"])
        self.assertTrue(described["sharepoint_site"]["requires_model"])
        self.assertFalse(described["sharepoint_site"]["requires_package"])

    def test_registry_returns_the_target(self):
        self.assertIsInstance(get_target("sharepoint_site"), SharePointSiteTarget)

    def test_validate_requires_a_model(self):
        with self.assertRaises(ValueError):
            SharePointSiteTarget().validate(PublishContext(target_config=dict(LIVE_CONFIG)))


class PageSetTest(RenderBase):
    def test_covers_every_entity_plus_indexes_and_domains(self):
        _, pages, summary = self.render()
        names = {page.name for page in pages}
        for expected in (
            "gov-index.aspx",
            "gov-principles.aspx",
            "gov-standards.aspx",
            "gov-patterns.aspx",
            "gov-domain-application-architecture.aspx",
            "gov-principle-bsa-01.aspx",
            "gov-standard-app-01.aspx",
            "gov-pattern-pat-001.aspx",
        ):
            with self.subTest(page=expected):
                self.assertIn(expected, names)
        self.assertEqual(summary["pages"], len(pages))
        self.assertEqual(summary["standards"], 1)

    def test_pages_are_sorted_by_name(self):
        _, pages, _ = self.render()
        self.assertEqual(
            [page.name for page in pages], sorted(page.name for page in pages)
        )

    def test_prefix_namespaces_every_page(self):
        _, pages, _ = self.render({"page_name_prefix": "eagov."})
        for page in pages:
            with self.subTest(page=page.name):
                self.assertTrue(page.name.startswith("eagov."))
                self.assertTrue(page.name.endswith(".aspx"))

    def test_empty_prefix_is_allowed(self):
        _, pages, _ = self.render({"page_name_prefix": ""})
        self.assertIn("index.aspx", {page.name for page in pages})

    def test_titles_lead_with_the_identifier(self):
        _, pages, _ = self.render()
        page = next(p for p in pages if p.name == "gov-standard-app-01.aspx")
        self.assertTrue(page.title.startswith("APP-01"))

    def test_eyebrow_carries_kind_and_classification(self):
        _, pages, _ = self.render()
        page = next(p for p in pages if p.name == "gov-standard-app-01.aspx")
        self.assertEqual(page.eyebrow, "Standard · Internal")


class HtmlFidelityTest(RenderBase):
    """The rendered HTML has to survive SharePoint's sanitizer."""

    def all_html(self):
        _, pages, _ = self.render()
        return {page.name: page.inner_html for page in pages}

    def test_only_sanitizer_safe_elements_are_emitted(self):
        for name, html in self.all_html().items():
            for tag in set(re.findall(r"<\s*/?\s*([a-zA-Z][a-zA-Z0-9]*)", html)):
                with self.subTest(page=name, tag=tag):
                    self.assertIn(tag.lower(), ALLOWED_TAGS)

    def test_no_h1_because_the_title_area_supplies_the_heading(self):
        for name, html in self.all_html().items():
            with self.subTest(page=name):
                self.assertNotIn("<h1", html)

    def test_no_class_attributes_because_no_stylesheet_can_be_attached(self):
        for name, html in self.all_html().items():
            with self.subTest(page=name):
                self.assertNotIn("class=", html)

    def test_inline_styles_only_appear_on_table_columns(self):
        for name, html in self.all_html().items():
            for match in re.finditer(r"<([a-zA-Z]+)[^>]*style=", html):
                with self.subTest(page=name):
                    self.assertEqual(match.group(1), "col")

    def test_no_scripting_or_embedded_markup(self):
        for name, html in self.all_html().items():
            with self.subTest(page=name):
                self.assertNotIn("<script", html.lower())
                self.assertNotIn("<style", html.lower())
                self.assertNotIn("onclick", html.lower())
                self.assertNotIn("javascript:", html.lower())

    def test_authored_content_is_html_escaped(self):
        model = sample_model()
        model["standards"][0]["title"] = 'Ampersand & <script>alert("x")</script>'
        model["standards"][0]["verification_summary"] = "<img onerror=alert(1)>"
        _, pages, _ = self.render(model=model)
        by_name = {page.name: page for page in pages}

        # The title reaches the body through the standards index link label.
        index = by_name["gov-standards.aspx"].inner_html
        self.assertNotIn("<script>alert", index)
        self.assertIn("&lt;script&gt;", index)
        self.assertIn("&amp;", index)

        detail = by_name["gov-standard-app-01.aspx"].inner_html
        self.assertNotIn("<img", detail)
        self.assertIn("&lt;img onerror=alert(1)&gt;", detail)

    def test_page_title_is_sent_as_data_not_markup(self):
        """`title` is a JSON string property, so it must stay unescaped."""
        model = sample_model()
        model["standards"][0]["title"] = "Ampersand & more"
        _, pages, _ = self.render(model=model)
        page = next(p for p in pages if p.name == "gov-standard-app-01.aspx")
        self.assertEqual(page.title, "APP-01 Ampersand & more")

    def test_standards_index_renders_a_real_table(self):
        _, pages, _ = self.render()
        html = next(p.inner_html for p in pages if p.name == "gov-standards.aspx")
        self.assertIn("<table>", html)
        self.assertIn("<thead>", html)
        self.assertIn("<th>Severity</th>", html)
        self.assertIn("<colgroup>", html)


class ContentTest(RenderBase):
    def page_html(self, name, overrides=None, model=None):
        _, pages, _ = self.render(overrides, model)
        return next(page.inner_html for page in pages if page.name == name)

    def test_standard_page_carries_requirements_and_traceability(self):
        html = self.page_html("gov-standard-app-01.aspx")
        self.assertIn("Owner must be populated.", html)
        self.assertIn("Ownership must stay current.", html)
        self.assertIn("gov-principle-bsa-01.aspx", html)
        self.assertIn("gov-pattern-pat-001.aspx", html)
        self.assertIn("TOGAF10-EA-GOV", html)
        self.assertIn("Presence check on systems.owner_org_id", html)
        self.assertIn("Key control", html)

    def test_principle_page_links_to_implementing_standards(self):
        html = self.page_html("gov-principle-bsa-01.aspx")
        self.assertIn("Decisions must trace to a clear business purpose.", html)
        self.assertIn("gov-standard-app-01.aspx", html)

    def test_pattern_page_links_to_satisfied_standards(self):
        html = self.page_html("gov-pattern-pat-001.aspx")
        self.assertIn("gov-standard-app-01.aspx", html)
        self.assertIn("HIGH", html)

    def test_every_page_carries_navigation_to_the_four_sections(self):
        """Nav is in page content because site chrome is unreachable by API.

        The section a reader is already in is emphasised rather than linked, so
        a page carries three links plus its own label rather than four links.
        """
        _, pages, _ = self.render()
        for page in pages:
            with self.subTest(page=page.name):
                for label in ("Overview", "Principles", "Standards", "Patterns"):
                    self.assertIn(label, page.inner_html)
                links = re.findall(
                    r'href="[^"]*gov-(index|principles|standards|patterns)\.aspx"',
                    page.inner_html,
                )
                self.assertGreaterEqual(len(set(links)), 3)

    def test_navigation_can_be_switched_off(self):
        html = self.page_html("gov-standard-app-01.aspx", {"navigation_mode": "none"})
        self.assertNotIn("gov-principles.aspx", html)
        self.assertIn("Owner must be populated.", html)

    def test_links_are_server_relative_when_site_url_is_set(self):
        html = self.page_html("gov-index.aspx")
        self.assertIn('href="/sites/governance/SitePages/gov-standards.aspx"', html)

    def test_page_url_base_overrides_the_derived_folder(self):
        html = self.page_html("gov-index.aspx", {"page_url_base": "sites/other/SitePages"})
        self.assertIn('href="/sites/other/SitePages/gov-standards.aspx"', html)

    def test_links_fall_back_to_bare_names_without_a_site_url(self):
        config = SharePointSiteConfig.from_mapping({"site_url": ""})
        pages, summary = render_site_pages(sample_model(), config)
        html = next(p.inner_html for p in pages if p.name == "gov-index.aspx")
        self.assertIn('href="gov-standards.aspx"', html)
        self.assertEqual(summary["link_base"], "relative")

    def test_all_internal_links_resolve_to_a_generated_page(self):
        _, pages, _ = self.render()
        names = {page.name for page in pages}
        broken = []
        for page in pages:
            for href in re.findall(r'href="([^"]+)"', page.inner_html):
                if href.rsplit("/", 1)[-1] not in names:
                    broken.append(f"{page.name} -> {href}")
        self.assertEqual(broken, [])

    def test_no_timestamp_appears_in_page_content(self):
        """A publish timestamp would move the hash on every run."""
        model = sample_model()
        _, pages, _ = self.render(model=model)
        for page in pages:
            with self.subTest(page=page.name):
                self.assertNotIn(model["generated_at"], page.inner_html)
                self.assertNotIn("2026", page.inner_html)


class GraphBodyTest(RenderBase):
    def body(self, name="gov-standard-app-01.aspx", overrides=None):
        config, pages, _ = self.render(overrides)
        page = next(p for p in pages if p.name == name)
        return page.to_graph_body(config)

    def test_odata_type_is_present_because_graph_cannot_parse_without_it(self):
        self.assertEqual(self.body()["@odata.type"], "#microsoft.graph.sitePage")

    def test_layout_is_a_single_full_width_text_web_part(self):
        canvas = self.body()["canvasLayout"]
        sections = canvas["horizontalSections"]
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]["layout"], "oneColumn")
        columns = sections[0]["columns"]
        self.assertEqual(len(columns), 1)
        self.assertEqual(columns[0]["width"], 12)
        webparts = columns[0]["webparts"]
        self.assertEqual(len(webparts), 1)
        self.assertEqual(webparts[0]["id"], TEXT_WEB_PART_ID)
        self.assertIn("innerHtml", webparts[0])
        self.assertNotIn("webPartType", webparts[0])

    def test_page_layout_and_comment_flags_come_from_config(self):
        body = self.body(overrides={"page_layout": "home", "show_comments": True})
        self.assertEqual(body["pageLayout"], "home")
        self.assertTrue(body["showComments"])
        self.assertFalse(body["showRecommendedPages"])

    def test_title_area_shows_the_eyebrow_and_hides_authorship(self):
        title_area = self.body()["titleArea"]
        self.assertTrue(title_area["showTextBlockAboveTitle"])
        self.assertEqual(title_area["textAboveTitle"], "Standard · Internal")
        self.assertFalse(title_area["showAuthor"])
        self.assertFalse(title_area["showPublishedDate"])


class DeterminismTest(RenderBase):
    def test_rendering_twice_produces_identical_pages(self):
        first = self.render()[1]
        second = self.render()[1]
        self.assertEqual(
            [(p.name, p.title, p.inner_html) for p in first],
            [(p.name, p.title, p.inner_html) for p in second],
        )

    def test_content_hash_is_independent_of_model_ordering(self):
        model = sample_model()
        model["standards"].append(copy.deepcopy(model["standards"][0]))
        model["standards"][1]["id"] = "APP-02"
        model["standards"][1]["title"] = "Second standard"

        shuffled = copy.deepcopy(model)
        shuffled["standards"].reverse()

        config = SharePointSiteConfig.from_mapping(LIVE_CONFIG)
        ordered_pages, _ = render_site_pages(model, config)
        shuffled_pages, _ = render_site_pages(shuffled, config)
        self.assertEqual(
            [(p.name, p.content_sha256(config)) for p in ordered_pages],
            [(p.name, p.content_sha256(config)) for p in shuffled_pages],
        )

    def test_plan_reports_the_same_digest_on_repeat_runs(self):
        target = SharePointSiteTarget()
        first = target.plan(self.context())
        second = target.plan(self.context())
        self.assertEqual(first["content_sha256"], second["content_sha256"])
        self.assertTrue(first["content_sha256"])

    def test_reference_lists_are_sorted_rather_than_authored_order(self):
        model = sample_model()
        model["standards"][0]["reference_ids"] = ["ZZZ-01", "AAA-01"]
        _, pages, _ = self.render(model=model)
        html = next(
            p.inner_html for p in pages if p.name == "gov-standard-app-01.aspx"
        )
        self.assertIn("AAA-01, ZZZ-01", html)


class PlanTest(RenderBase):
    def plan(self, config=None, http_client=None):
        return SharePointSiteTarget().plan(
            self.context(config=config, http_client=http_client)
        )

    def test_plan_without_credentials_never_calls_the_tenant(self):
        fake = FakeGraph()
        result = self.plan(config={"site_title": "Offline"}, http_client=fake)
        self.assertEqual(fake.calls, [])
        self.assertEqual(result["resolution"], "unresolved")
        self.assertIn("credentials are not configured", result["resolution_detail"])
        self.assertTrue(result["ok"])
        self.assertGreater(result["action_count"], 0)

    def test_plan_without_a_transport_still_produces_a_reviewable_plan(self):
        result = self.plan()
        self.assertEqual(result["resolution"], "unresolved")
        self.assertIn("no HTTP transport", result["resolution_detail"])
        self.assertEqual(
            {action["kind"] for action in result["actions"]}, {"page"}
        )
        self.assertEqual(result["summary"]["unresolved"], result["summary"]["pages"])

    def test_plan_resolves_create_versus_update_against_the_site(self):
        fake = FakeGraph(
            existing=[
                {"id": "p-1", "name": "gov-standard-app-01.aspx"},
                {"id": "p-2", "name": "gov-index.aspx"},
                {"id": "p-3", "name": "Unrelated.aspx"},
            ]
        )
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            result = self.plan(http_client=fake)

        self.assertEqual(result["resolution"], "resolved")
        by_name = {page["name"]: page for page in result["pages"]}
        self.assertEqual(by_name["gov-standard-app-01.aspx"]["operation"], "update")
        self.assertEqual(by_name["gov-standard-app-01.aspx"]["page_id"], "p-1")
        self.assertEqual(by_name["gov-patterns.aspx"]["operation"], "create")
        self.assertEqual(result["summary"]["updates"], 2)
        self.assertEqual(
            result["summary"]["creates"], result["summary"]["pages"] - 2
        )

    def test_plan_performs_no_writes(self):
        fake = FakeGraph(existing=[{"id": "p-1", "name": "gov-index.aspx"}])
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            self.plan(http_client=fake)
        self.assertEqual(fake.write_operations(), [])
        self.assertEqual(fake.created, [])
        self.assertEqual(fake.updated, [])

    def test_plan_matches_existing_pages_case_insensitively(self):
        """SharePoint file names are case-insensitive, so a case variant is the same page."""
        fake = FakeGraph(existing=[{"id": "p-1", "name": "GOV-Index.ASPX"}])
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            result = self.plan(http_client=fake)
        by_name = {page["name"]: page for page in result["pages"]}
        self.assertEqual(by_name["gov-index.aspx"]["operation"], "update")

    def test_plan_follows_paged_listings(self):
        fake = FakeGraph(
            existing=[
                {"id": "p-1", "name": "gov-index.aspx"},
                {"id": "p-2", "name": "gov-standards.aspx"},
            ],
            list_pages_in_chunks=True,
        )
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            result = self.plan(http_client=fake)
        self.assertEqual(fake.operations().count("list"), 2)
        self.assertEqual(result["summary"]["updates"], 2)

    def test_plan_degrades_when_the_tenant_is_unreachable(self):
        fake = FakeGraph(responses={"list": FakeResponse(500, {"error": {"code": "x"}})})
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            result = self.plan(http_client=fake)
        self.assertTrue(result["ok"])
        self.assertEqual(result["resolution"], "unresolved")
        self.assertTrue(result["errors"])
        self.assertGreater(result["action_count"], 0)

    def test_plan_reports_whether_pages_would_be_published(self):
        self.assertTrue(self.plan()["will_publish"])
        result = SharePointSiteTarget().plan(
            self.context(config={**LIVE_CONFIG, "publish_pages": False})
        )
        self.assertFalse(result["will_publish"])

    def test_plan_writes_evidence_without_touching_the_tenant(self):
        evidence = self.root / "evidence" / "dry_run.json"
        fake = FakeGraph()
        SharePointSiteTarget().plan(
            PublishContext(
                target_config={"site_title": "Offline"},
                model_path=self.model_path,
                evidence_path=evidence,
                http_client=fake,
            )
        )
        payload = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(payload["mode"], "dry-run")
        self.assertTrue(payload["files"])
        self.assertEqual(fake.calls, [])


class PublishTest(RenderBase):
    def publish(self, config=None, fake=None, secret="secret"):
        fake = fake or FakeGraph()
        env = {SECRET_ENV: secret} if secret is not None else {}
        with mock.patch.dict(os.environ, env, clear=secret is None):
            result = SharePointSiteTarget().publish(
                self.context(config=config, http_client=fake)
            )
        return result, fake

    def test_publish_creates_and_publishes_every_page_on_an_empty_site(self):
        result, fake = self.publish()
        self.assertTrue(result["ok"])
        self.assertEqual(result["summary"]["creates"], result["summary"]["pages"])
        self.assertEqual(result["summary"]["updates"], 0)
        self.assertEqual(len(fake.created), result["summary"]["pages"])
        self.assertEqual(len(fake.published), result["summary"]["pages"])
        self.assertTrue(all(page["ok"] for page in result["pages"]))
        self.assertTrue(all(page["published"] for page in result["pages"]))

    def test_republishing_updates_and_creates_nothing(self):
        _, first = self.publish()
        existing = [
            {"id": f"p-{index}", "name": body["name"]}
            for index, body in enumerate(first.created)
        ]
        result, second = self.publish(fake=FakeGraph(existing=existing))
        self.assertTrue(result["ok"])
        self.assertEqual(second.created, [])
        self.assertEqual(result["summary"]["creates"], 0)
        self.assertEqual(result["summary"]["updates"], result["summary"]["pages"])
        self.assertEqual(len(second.updated), result["summary"]["pages"])

    def test_update_sends_the_whole_canvas_because_graph_rejects_partial_updates(self):
        result, fake = self.publish(
            fake=FakeGraph(existing=[{"id": "p-1", "name": "gov-index.aspx"}])
        )
        _, body = next(entry for entry in fake.updated if entry[0] == "p-1")
        self.assertIn("canvasLayout", body)
        self.assertIn("horizontalSections", body["canvasLayout"])
        self.assertEqual(body["@odata.type"], "#microsoft.graph.sitePage")
        self.assertTrue(result["ok"])

    def test_publish_pages_false_leaves_drafts(self):
        result, fake = self.publish(config={**LIVE_CONFIG, "publish_pages": False})
        self.assertTrue(result["ok"])
        self.assertEqual(fake.published, [])
        self.assertEqual(result["summary"]["published"], 0)
        self.assertTrue(all(page["published"] is False for page in result["pages"]))

    def test_publish_records_the_page_url_for_evidence(self):
        result, _ = self.publish()
        page = next(p for p in result["pages"] if p["name"] == "gov-index.aspx")
        self.assertIn("SitePages/gov-index.aspx", page["web_url"])
        self.assertTrue(page["content_sha256"])

    def test_publish_writes_evidence(self):
        evidence = self.root / "evidence" / "publish.json"
        fake = FakeGraph()
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            SharePointSiteTarget().publish(
                PublishContext(
                    target_config=dict(LIVE_CONFIG),
                    model_path=self.model_path,
                    evidence_path=evidence,
                    http_client=fake,
                )
            )
        payload = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(payload["mode"], "publish")
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["target"]["site_url"], LIVE_CONFIG["site_url"])

    def test_publish_authenticates_before_writing(self):
        _, fake = self.publish()
        operations = fake.operations()
        self.assertEqual(operations[0], "token")
        self.assertLess(operations.index("list"), operations.index("create"))


class FailureTest(RenderBase):
    def test_missing_credentials_name_the_missing_fields_and_the_permission(self):
        with self.assertRaises(PublishConfigError) as raised:
            SharePointSiteTarget().publish(
                self.context(config={"site_title": "x"}, http_client=FakeGraph())
            )
        details = raised.exception.details
        self.assertEqual(
            details["missing_fields"], ["tenant_id", "client_id", "site_url"]
        )
        self.assertEqual(details["required_permission"], REQUIRED_APPLICATION_PERMISSION)

    def test_site_chrome_navigation_is_refused_with_an_actionable_reason(self):
        """Site chrome is available, but only to a certificate credential.

        This used to be a flat refusal. It is now a refusal of the *combination*
        of `site_chrome` and a client secret, and the message has to say which
        of the two to change. Certificate-based chrome publishing is covered in
        `test_sharepoint_certificate_auth.py`.
        """
        with self.assertRaises(PublishConfigError) as raised:
            SharePointSiteTarget().publish(
                self.context(
                    config={**LIVE_CONFIG, "navigation_mode": "site_chrome"},
                    http_client=FakeGraph(),
                )
            )
        message = raised.exception.message
        self.assertIn("certificate", message)
        self.assertIn("client secret", message)
        self.assertIn("in_page", message)
        self.assertEqual(
            raised.exception.details["blocking_capability"],
            "certificate-based app-only auth for SharePoint REST",
        )

    def test_permission_failure_on_write_names_the_missing_grant(self):
        fake = FakeGraph(
            responses={
                "create": FakeResponse(
                    403, {"error": {"code": "accessDenied", "message": "no"}}
                )
            }
        )
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            result = SharePointSiteTarget().publish(
                self.context(http_client=fake)
            )
        self.assertFalse(result["ok"])
        self.assertEqual(result["summary"]["failed"], result["summary"]["pages"])
        error = result["errors"][0]
        self.assertEqual(error["code"], "sharepoint_permission_error")
        self.assertIn(REQUIRED_APPLICATION_PERMISSION, error["message"])
        self.assertIn("Sites.Selected", error["message"])
        self.assertEqual(
            error["details"]["required_permission"], REQUIRED_APPLICATION_PERMISSION
        )
        self.assertFalse(any(action["ok"] for action in result["actions"]))

    def test_permission_failure_on_listing_aborts_rather_than_half_publishing(self):
        fake = FakeGraph(responses={"list": FakeResponse(403, {"error": {"code": "x"}})})
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            with self.assertRaises(SharePointPermissionError):
                SharePointSiteTarget().publish(self.context(http_client=fake))
        self.assertEqual(fake.write_operations(), [])

    def test_missing_secret_is_reported_before_any_request_to_the_site(self):
        fake = FakeGraph()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingSecretError) as raised:
                SharePointSiteTarget().publish(self.context(http_client=fake))
        self.assertEqual(raised.exception.details["credential_env_var"], SECRET_ENV)
        self.assertEqual(fake.calls, [])

    def test_publish_without_a_transport_refuses_instead_of_dialling_out(self):
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            with self.assertRaises(PublishError) as raised:
                SharePointSiteTarget().publish(self.context())
        self.assertIn("HTTP transport", raised.exception.message)

    def test_invalid_config_values_are_listed(self):
        with self.assertRaises(PublishConfigError) as raised:
            SharePointSiteConfig.from_mapping(
                {
                    "page_layout": "carousel",
                    "navigation_mode": "magic",
                    "page_name_prefix": "bad/prefix",
                    "publish_pages": "yes",
                    "max_retries": 0,
                }
            )
        self.assertEqual(
            raised.exception.details["invalid_fields"],
            [
                "max_retries",
                "navigation_mode",
                "page_layout",
                "page_name_prefix",
                "publish_pages",
            ],
        )

    def test_bad_config_surfaces_on_validate_before_any_work(self):
        with self.assertRaises(PublishConfigError):
            SharePointSiteTarget().validate(
                self.context(config={**LIVE_CONFIG, "page_layout": "carousel"})
            )


class ThrottlingTest(RenderBase):
    def test_throttled_write_is_retried_honouring_retry_after(self):
        fake = FakeGraph(
            responses={
                "create": [
                    FakeResponse(429, {"error": {"code": "activityLimitReached"}}, {"Retry-After": "7"}),
                ]
            }
        )
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            with mock.patch("docs_studio_publish.sharepoint_pages.time.sleep") as sleep:
                result = SharePointSiteTarget().publish(
                    self.context(
                        config={**LIVE_CONFIG, "retry_delay_seconds": 1},
                        http_client=fake,
                    )
                )
        self.assertTrue(result["ok"])
        self.assertEqual(sleep.call_args_list[0], mock.call(7.0))

    def test_persistent_throttling_fails_the_page_with_the_status(self):
        fake = FakeGraph(
            responses={"create": FakeResponse(429, {"error": {"code": "limit"}})}
        )
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            with mock.patch("docs_studio_publish.sharepoint_pages.time.sleep"):
                result = SharePointSiteTarget().publish(
                    self.context(http_client=fake)
                )
        self.assertFalse(result["ok"])
        error = result["errors"][0]
        self.assertEqual(error["code"], "sharepoint_page_error")
        self.assertEqual(error["details"]["status_code"], 429)
        self.assertEqual(error["details"]["attempts"], 3)


class ClientTest(unittest.TestCase):
    """The Graph client's own contract, independent of rendering."""

    def client(self, fake, **overrides):
        config = SharePointSiteConfig.from_mapping({**LIVE_CONFIG, **overrides})
        return SharePointPagesClient(
            config=config.to_publish_config(),
            http_client=fake,
            user_agent=config.user_agent,
        )

    def test_listing_never_expands_canvas_layout(self):
        """Expanding it returns HTTP 500 for some pages (sp-dev-docs issue 9637)."""
        fake = FakeGraph()
        client = self.client(fake)
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            client.authenticate()
        client.list_pages()
        list_url = next(url for operation, url in fake.calls if operation == "list")
        self.assertNotIn("expand", list_url)
        self.assertIn("$select=", list_url)

    def test_user_agent_decorates_traffic_when_configured(self):
        captured = {}

        class Recording(FakeGraph):
            def get(self, url, **kwargs):
                captured.update(kwargs.get("headers") or {})
                return super().get(url, **kwargs)

        fake = Recording()
        client = self.client(fake, user_agent="NONISV|Acme|Docs/1.0")
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            client.authenticate()
        client.list_pages()
        self.assertEqual(captured["User-Agent"], "NONISV|Acme|Docs/1.0")
        self.assertEqual(captured["Accept"], "application/json;odata.metadata=none")

    def test_transport_errors_are_wrapped_rather_than_leaked(self):
        class Broken(FakeGraph):
            def get(self, url, **kwargs):
                if "/pages" in url:
                    raise ConnectionError("dns")
                return super().get(url, **kwargs)

        client = self.client(Broken())
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            client.authenticate()
        with mock.patch("docs_studio_publish.sharepoint_pages.time.sleep"):
            with self.assertRaises(PublishError) as raised:
                client.list_pages()
        self.assertEqual(raised.exception.details["reason"], "transport_error")

    def test_publish_action_tolerates_an_empty_204_body(self):
        fake = FakeGraph()
        client = self.client(fake)
        with mock.patch.dict(os.environ, {SECRET_ENV: "secret"}):
            client.authenticate()
        client.publish_page("p-1", page_name="gov-index.aspx")
        self.assertEqual(fake.published, ["p-1"])


if __name__ == "__main__":
    unittest.main()
