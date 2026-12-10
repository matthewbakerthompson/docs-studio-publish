# Plan 1: Location-neutral configuration and the approval gate on either host

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every organization-specific location in the toolchain comes from configuration, and the governance approval gate works whether the governance repository is on Azure Repos or on GitHub.

**Architecture:** This plan adds three things.
- A top-level `links` block in the governance repository's publish config, read by a new `links.py` and handed to every target through `PublishContext`.
- A `platform.yaml` profile in the governance repository, read by a new `platform.py`, that names the repository host.
- A test that fails on any hardcoded location in shipped files.

The approval gate keeps Azure DevOps as the approval authority. Only the pull-request lookup, the pull-request number and the pull-request link change with the host.

**Tech Stack:** Python 3.11+, PyYAML (already pinned), unittest run by pytest, PowerShell 7 scripts, Azure Pipelines YAML.

**Spec:** `docs/superpowers/specs/2026-12-07-docs-studio-publish-distribution-design.md` (sections 6.6 and 6.8). Roadmap: `docs/superpowers/plans/2026-12-07-docs-studio-publish-roadmap.md`.

**Where to work:**
- **`C:\dev\architecture\docs-studio-publish`.** Branch `feature/location-neutral-config` from `feature/external-governance-repo`. PR #4 is still open; if it has merged, branch from `main` instead. Paths below without a repository prefix are in this repository.
- **`C:\dev\architecture\architecture-governance-method`.** Run `git fetch origin` first, then branch `feature/platform-profile` from `origin/main`. The local `origin/main` is stale. Paths below prefixed `governance:` are in this repository.

**Commands:** run the tests from the toolchain root with
`python -m pytest <file> -v`.

## Global Constraints

- No repository URL, organization, project, team, tenant, feed or host name in code, templates or shipped defaults (spec 6.6).
- The Azure DevOps Environment check stays the approval authority on both hosts. Evidence, the segregation-of-duties rule and the fingerprint binding are unchanged (spec 6.8).
- The host vocabulary is exactly `azure_repos` and `github`. It is used for both the platform profile and the pull-request provider.
- The platform profile's format name is `platform-profile/1`. Adding keys is a minor change. Renaming or removing a key changes the format name (same rule as `governance-index/1`).
- Link placeholders are `{path}`, `{commit}`, `{ref}`, `{version}`, `{kind}`, `{id}`, `{id_lower}` and `{name}`. No others are accepted.
- Python dependencies are installed only from the hash-checked lock files. This plan adds none.
- Every new or changed file is UTF-8, and generated output stays byte-stable.

**Deviations from the spec, decided while planning:**
- The link block is a top-level `links` key, not `publishing.links`. Every block under `publishing` is a target's section (`config.configured_target_names`), and `links` is not a target.
- There is no `pull_request_url_template`. The pull-request link is derived from the host kind:
  - on Azure Repos, from pipeline-supplied variables;
  - on GitHub, from `repository.web_url`.

  So no template is needed, and none can be left unset.
- `platform.yaml` holds only `format` and `repository` in this plan. Later plans add their own sections (CI flavour, teams, release store, registry variables) when they first read them.

## Review Focus

1. **GitHub's pull-request number.** For a GitHub pull request, Azure Pipelines puts an internal id in `System.PullRequest.PullRequestId`. The number in `refs/pull/<n>/merge` and in the GitHub UI is in `System.PullRequest.PullRequestNumber`. Evidence built from the id would never match the Publish stage's download. The pipeline must choose the number on GitHub. Pinned in Task 5.
2. **Paths that need encoding.** A source path with spaces or Windows separators (`standards\APP domain\APP-01.md`) must still produce a working link. Pinned in Task 1.
3. **A GitHub Enterprise API base URL with a trailing slash or `/api/v3`.** It must be normalized, never doubled into `//repos`. Pinned in Task 2.
4. **A template containing a literal brace** (`{{` or `}}`). It must render as a single brace, not be refused as an unknown placeholder. Pinned in Task 1.
5. **`paths.platform` naming a file that does not exist.** It must fail with a message naming the missing file, not a bare `FileNotFoundError`. Pinned in Task 2.

---

### Task 1: Link templates

**Files:**
- Create: `docs_studio_publish/links.py`
- Modify: `docs_studio_publish/targets/base.py:26-50` (`PublishContext`)
- Modify: `docs_studio_publish/cli.py:579-600` (`_run_target`)
- Modify: `docs_studio_publish/targets/backstage.py:147-158` (`_render`)
- Test: `scripts/testing/publish/test_links.py`
- Modify: `scripts/testing/publish/test_targets.py` (Backstage fallback tests)

**Interfaces:**
- Produces:
  - `links.LINK_TEMPLATE_KEYS: Tuple[str, ...]`: `("source_url_template", "source_at_commit_url_template", "edit_url_template", "backstage_entity_url_template")`.
  - `links.PLACEHOLDERS: FrozenSet[str]`: the eight names in Global Constraints.
  - `links.LinkTemplates`: a frozen dataclass, with one `str` field per key (default `""`).
  - `LinkTemplates.from_mapping(block: Mapping[str, Any]) -> LinkTemplates`.
  - `LinkTemplates.from_config(document: Mapping[str, Any]) -> LinkTemplates`. It reads `document["links"]`, and treats a missing block as empty.
  - `LinkTemplates.render(key: str, **values: str) -> str`.
  - `PublishContext.links: Mapping[str, Any]`: the raw block, default empty.
- Errors: `docs_studio_publish.errors.PublishConfigError`, as `config.py` already uses it.

- [ ] **Step 1: Write the failing tests** in `scripts/testing/publish/test_links.py` (a `unittest.TestCase` class `LinkTemplatesTest`)

```python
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

# Review Focus 2
def test_a_path_is_normalized_and_encoded(self):
    links = LinkTemplates.from_mapping({"source_url_template": "https://x.example.test/{path}"})
    self.assertEqual(
        links.render("source_url_template", path="standards\\APP domain\\APP-01.md"),
        "https://x.example.test/standards/APP%20domain/APP-01.md",
    )

# Review Focus 4
def test_literal_braces_render_as_single_braces(self):
    links = LinkTemplates.from_mapping({"source_url_template": "https://x.example.test/{{raw}}/{path}"})
    self.assertEqual(links.render("source_url_template", path="a.md"), "https://x.example.test/{raw}/a.md")
```

- [ ] **Step 2: Run them and confirm they fail**

Run: `python -m pytest scripts/testing/publish/test_links.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'docs_studio_publish.links'`

- [ ] **Step 3: Implement `docs_studio_publish/links.py`**
- Use `string.Formatter().parse` to find each template's field names. Reject any that is not in `PLACEHOLDERS`, naming the template key and the field.
- Ignore keys that are `notes` or end in `_notes`.
- `render` returns `""` for an empty template.
- For `path` only, replace `\` with `/`, then `urllib.parse.quote(value, safe="/")`. Other values are inserted as given.
- A field the template uses but `render` was not given raises `PublishConfigError`, naming the key and the field.

- [ ] **Step 4: Run them and confirm they pass**

Run: `python -m pytest scripts/testing/publish/test_links.py -v`
Expected: 8 passed

- [ ] **Step 5: Write the failing Backstage tests** in `scripts/testing/publish/test_targets.py`
- `test_backstage_uses_the_shared_source_and_edit_links_when_its_own_are_empty`
  - Setup: `publishing.backstage.source_url_template` is `""`, and the context's `links` has `{"source_url_template": "https://git.example.test/gov?path=/{path}", "edit_url_template": "https://git.example.test/gov/edit?path=/{path}"}`.
  - Assert: a generated standard entity's `backstage.io/view-url` and `backstage.io/edit-url` equal the rendered values for that entity's `source_path`.
- `test_backstage_keeps_its_own_link_when_both_are_set`
  - Setup: the target section's `source_url_template` is `https://own.example.test/{path}`, and `links` sets a different one.
  - Assert: `view-url` uses `own.example.test`.

Build the context the way the existing Backstage tests in that file do, adding `links=...` to `PublishContext`.

- [ ] **Step 6: Run them and confirm they fail**

Run: `python -m pytest scripts/testing/publish/test_targets.py -k shared_source -v`
Expected: FAIL: `PublishContext.__init__() got an unexpected keyword argument 'links'`

- [ ] **Step 7: Implement the wiring**
- Add `links: Mapping[str, Any] = field(default_factory=dict)` to `PublishContext`. Its comment follows the `governance` field's: shared by every target, read from the build config's top level.
- In `cli._run_target`, call `LinkTemplates.from_config(document)` before building the context, so a bad block fails before any target runs. Pass `links=document.get("links") or {}`.
- In `BackstageTarget._render`, the target's own keys win. When a key is empty, use the matching shared template from `LinkTemplates.from_mapping(context.links)`. The existing `.format(path=...)` calls become `render(..., path=source_path)`, so the path encoding applies to both sources.

- [ ] **Step 8: Run the Backstage and link tests**

Run: `python -m pytest scripts/testing/publish/test_targets.py scripts/testing/publish/test_links.py -v`
Expected: all pass, including the existing Backstage tests

- [ ] **Step 9: Commit**

```bash
git add docs_studio_publish/links.py docs_studio_publish/targets/base.py docs_studio_publish/cli.py docs_studio_publish/targets/backstage.py scripts/testing/publish/test_links.py scripts/testing/publish/test_targets.py
git commit -m "Read every target's links from one block of templates"
```

---

### Task 2: The platform profile

**Files:**
- Create: `docs_studio_publish/platform.py` (module plus `main()` for `python -m docs_studio_publish.platform`)
- Modify: `docs_studio_publish/governance_repo.py:56-66` (`GOVERNED_PATH_KEYS` gains `"platform"`)
- Test: `scripts/testing/publish/test_platform.py`

**Interfaces:**
- Consumes: `governance_repo.load_manifest(root) -> GovernanceManifest` and `GovernanceManifest.path(key) -> Optional[Path]`.
- Produces:
  - Constants: `HOST_AZURE_REPOS = "azure_repos"`, `HOST_GITHUB = "github"`, `HOSTS = (HOST_AZURE_REPOS, HOST_GITHUB)`, `PLATFORM_FORMAT = "platform-profile/1"`.
  - `class PlatformError(ValueError)`.
  - `@dataclass(frozen=True) class Platform`, with fields `host: str`, `web_url: str` and `api_url: str`.
  - `Platform.get(dotted_key: str) -> str`. Keys are `repository.host`, `repository.web_url` and `repository.api_url`. Any other key raises `PlatformError`.
  - `Platform.pull_request_url(number: int, *, repository: str, collection_uri: str = "", project: str = "") -> str`.
  - `load_platform(governance_root: os.PathLike | str) -> Platform`.
  - The CLI:
    - `python -m docs_studio_publish.platform get <dotted_key> --governance-root <dir>` prints the value and exits 0.
    - `python -m docs_studio_publish.platform pull-request-url --governance-root <dir> --number <n> --repository <r> [--collection-uri <c> --project <p>]` prints the link.
    - Any `PlatformError` prints its message to stderr and exits 2.

**The file this reads** (`platform.yaml`, at `paths.platform` in `governance.yaml`):

```yaml
format: platform-profile/1
repository:
  host: azure_repos          # azure_repos | github
  web_url: ""                # github: the web base, e.g. https://github.example.test
  api_url: ""                # github: the REST base, e.g. https://github.example.test/api/v3
```

- [ ] **Step 1: Write the failing tests** in `scripts/testing/publish/test_platform.py`
- Each test writes a temporary governance root with a minimal `governance.yaml` (`paths: {platform: platform.yaml}`) and the profile under test.
- Write `test_an_azure_repos_profile_loads_and_answers_get`:
  - assert `load_platform(root).get("repository.host") == "azure_repos"`.
- Write `test_github_needs_web_and_api_urls`:
  - `host: github` with empty `api_url` raises `PlatformError`;
  - the message contains `repository.api_url`.
- Write `test_an_unknown_host_is_refused`:
  - `host: bitbucket` raises `PlatformError`;
  - the message lists `azure_repos` and `github`.
- Write `test_a_placeholder_left_in_is_refused`:
  - `web_url: <GITHUB_WEB_URL>` with `host: github` raises `PlatformError`;
  - the message contains "placeholder".
- Write `test_an_unknown_top_level_key_is_refused`:
  - adding `teams: {}` raises `PlatformError`.
- Write `test_a_format_other_than_platform_profile_1_is_refused`.
- Write `test_a_manifest_without_paths_platform_is_refused`:
  - the message contains `paths.platform`.
- Write `test_a_missing_profile_file_is_named` (Review Focus 5):
  - `paths.platform: config/platform.yaml` with no such file raises `PlatformError`;
  - the message contains `config/platform.yaml`.
- Write `test_api_url_is_normalized` (Review Focus 3):
  - Load `api_url: https://github.example.test/api/v3/` and assert
    `Platform.api_url == "https://github.example.test/api/v3"`.
- Write `test_pull_request_urls_per_host`:
  - Azure Repos, `collection_uri="https://ado.example.test/coll/"`, `project="Arch"`, `repository="gov"`, `number=42` gives `"https://ado.example.test/coll/Arch/_git/gov/pullrequest/42"`.
  - GitHub, `web_url="https://github.example.test"`, `repository="ea/gov"`, `number=42` gives `"https://github.example.test/ea/gov/pull/42"`.
  - Azure Repos with an empty `collection_uri` raises `PlatformError`.
- Write `test_the_cli_prints_a_value_and_exits_two_on_error`:
  - call `platform.main([...])`;
  - capture stdout and stderr with `contextlib.redirect_stdout` and `redirect_stderr`.
- Write `test_the_profile_is_a_governed_path`:
  - `load_manifest(root).governed_prefixes()` contains `platform.yaml/`;
  - `approval.is_governance_path("platform.yaml", prefixes)` is True;
  - `approval.is_governance_path("platform.yaml.bak", prefixes)` is False.
  - `is_governance_path` matches a prefix with its trailing slash removed by equality, so a single file works as a governed path with no new code.

- [ ] **Step 2: Run them and confirm they fail**

Run: `python -m pytest scripts/testing/publish/test_platform.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'docs_studio_publish.platform'`

- [ ] **Step 3: Implement `docs_studio_publish/platform.py`**
- Parse with `yaml.safe_load`, as `governance_repo.load_manifest` does.
- The accepted top-level keys are `format` and `repository`. The accepted `repository` keys are `host`, `web_url` and `api_url`.
- A value starting with `<` and ending with `>` is a placeholder.
- Strip a trailing `/` from both URLs.
- Add `"platform"` to `GOVERNED_PATH_KEYS`. A change to the profile changes how the gate resolves pull requests, so it is reviewed like `pipelines`.

- [ ] **Step 4: Run them and confirm they pass**

Run: `python -m pytest scripts/testing/publish/test_platform.py scripts/testing/publish/test_governance_repo.py -v`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/platform.py docs_studio_publish/governance_repo.py scripts/testing/publish/test_platform.py
git commit -m "Read the repository host from the governance repository's platform profile"
```

---

### Task 3: No hardcoded locations in shipped files

**Files:**
- Create: `scripts/testing/tooling/test_no_hardcoded_locations.py`
- Modify: whatever the test finds. Known today: `scripts/sharepoint_connector.py:18` (`https://org.sharepoint.com/...`).

**Interfaces:**
- Produces: `find_locations(text: str) -> List[str]`, a module-level helper in the test file. Plan 2 reuses this test, extended to the moved tooling.

**What is scanned:**
- Under the toolchain root, `docs_studio_publish/`, `azure-pipelines/` and `backstage/`.
- `scripts/`, excluding `scripts/testing/`.
- `pyproject.toml` and `package.json`.
- File suffixes `.py`, `.ps1`, `.yml`, `.yaml`, `.json`, `.toml`, `.js`, `.ts` and `.md`.
- Skipped: `__pycache__`, `node_modules` and `*.egg-info`.
- Not scanned: `docs/`, `examples/` and the repository-root `.md` files. They are prose and samples.

**What is flagged** (case-insensitive):

| Pattern | Allowed exceptions |
|---|---|
| `github\.com/[A-Za-z0-9_.-]+` | Owner `actions` (`ALLOWED_GITHUB_OWNERS = {"actions"}`) |
| `dev\.azure\.com/[A-Za-z0-9_.-]+` | A segment starting with `{` or `<` |
| `[A-Za-z0-9-]+\.visualstudio\.com` | A host starting with `{` or `<` |
| `https?://[A-Za-z0-9-]+\.sharepoint\.com` | Hosts `example`, `contoso`, and a host starting with `{` or `<` |
| `\bea-platform\b`, `matthewbakerthompson` | None |

- [ ] **Step 1: Write the tests**
- Write `test_the_scanner_catches_each_pattern`:
  - each of `github.com/acme/x`, `https://dev.azure.com/acme`, `acme.visualstudio.com`, `https://acme.sharepoint.com/sites/a`, `ea-platform/registry` and `matthewbakerthompson` gives a non-empty `find_locations`.
  - each of `github.com/actions/checkout`, `https://dev.azure.com/{org}`, `https://<tenant>.sharepoint.com`, `https://contoso.sharepoint.com` and `https://example.sharepoint.com` gives an empty `find_locations`.
- Write `test_shipped_files_hold_no_organization_location`. It collects `(relative_path, line_number, match)` over the scanned set, and fails with every finding listed one per line.

- [ ] **Step 2: Run them and confirm the second fails on today's findings**

Run: `python -m pytest scripts/testing/tooling/test_no_hardcoded_locations.py -v`
Expected: `test_the_scanner_catches_each_pattern` PASS. `test_shipped_files_hold_no_organization_location` FAILS, listing at least `scripts/sharepoint_connector.py:18`.

- [ ] **Step 3: Replace each finding with a placeholder**
- `https://org.sharepoint.com/sites/architecture` becomes `https://<tenant>.sharepoint.com/sites/<site>`.
- Any other finding gets a `<...>` placeholder in the same style. Nothing gets added to an allow-list.

- [ ] **Step 4: Run them and confirm they pass**

Run: `python -m pytest scripts/testing/tooling/test_no_hardcoded_locations.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add scripts/testing/tooling/test_no_hardcoded_locations.py scripts/sharepoint_connector.py
git commit -m "Fail the suite on any organization's location in shipped files"
```

---

### Task 4: Resolve the approving pull request on GitHub

**Files:**
- Modify: `docs_studio_publish/ado_approval.py`, after `pull_request_for_merge_commit` (around line 588).
- Modify: `docs_studio_publish/ado_approval_cli.py:117-128` (`_cmd_resolve_pull_request`) and `:220-227` (the `resolve-pull-request` parser).
- Test: `scripts/testing/approval/test_environment_approval.py`. Add the class `GitHubPullRequestResolutionTest` after the existing resolution tests (around line 393).

**Interfaces:**
- Consumes: `platform.HOST_AZURE_REPOS`, `platform.HOST_GITHUB` and `platform.HOSTS` (Task 2).
- Produces:
  - `github_pull_request_for_merge_commit(payload: Any, *, merge_commit: str, target_branch: str) -> Tuple[int, str]`. It returns `(number, head_sha_lowercase)`.
  - `resolve_pull_request(host: str, payload: Any, *, merge_commit: str, target_branch: str = "") -> Tuple[int, str]`.
  - The `resolve-pull-request` CLI gains `--provider {azure_repos,github}`, default `azure_repos`, and `--target-branch`. Output keys stay unchanged: `pull_request_id` and `last_merge_source_commit`.
- **The GitHub payload** is the JSON list returned by `GET {api}/repos/{owner}/{repo}/commits/{sha}/pulls`. Fields read from each entry: `number`, `merged_at`, `merge_commit_sha`, `head.sha` and `base.ref`.

**Selection rule:**
- An entry counts only if all three hold:
  - `merged_at` is set;
  - `base.ref` equals `target_branch` with any `refs/heads/` prefix removed;
  - `merge_commit_sha` equals `merge_commit`, compared case-insensitively.
- No entry: raise `EnvironmentApprovalError` with the same "No completed pull request produced this commit..." message the Azure Repos path uses. Share the text through one module constant.
- More than one entry: raise the existing ambiguity error.

- [ ] **Step 1: Write the failing tests**
- The fixture helper:
  `_entry(number=42, merged=True, base="main", merge_sha=MERGE_COMMIT, head=PR_HEAD_COMMIT)`
  It returns `{"number": ..., "merged_at": "2026-12-07T10:00:00Z" if merged else None, "merge_commit_sha": ..., "head": {"sha": ...}, "base": {"ref": ...}}`.
- Write these tests:
  - `test_a_merged_commit_resolves_to_its_pull_request_number_and_head`: `[_entry()]` gives `(42, PR_HEAD_COMMIT)`.
  - `test_an_open_pull_request_containing_the_commit_is_ignored`: `[_entry(merged=False)]` raises, and the message contains "no completed pull request".
  - `test_a_pull_request_merged_into_another_branch_is_ignored`: `base="release"` with `target_branch="main"` raises.
  - `test_a_commit_that_is_not_the_merge_result_is_refused`: `merge_sha` set to another 40-hex value raises.
  - `test_two_merged_pull_requests_are_ambiguous`: `[_entry(42), _entry(43)]` raises.
  - `test_the_target_branch_may_carry_refs_heads`: `target_branch="refs/heads/main"` gives `(42, PR_HEAD_COMMIT)`.
  - `test_a_payload_that_is_not_a_list_is_refused`.
  - `test_a_malformed_commit_is_rejected`: `merge_commit="not-a-sha"` raises.
  - `test_both_hosts_reach_the_same_decision`:
    - `resolve_pull_request("azure_repos", <the existing class's _payload()>, merge_commit=MERGE_COMMIT)` equals `resolve_pull_request("github", [_entry()], merge_commit=MERGE_COMMIT, target_branch="main")`;
    - both raise for an empty result (`{"results": [{}]}` and `[]`).
  - `test_an_unknown_host_is_refused`: `resolve_pull_request("bitbucket", [], merge_commit=MERGE_COMMIT)` raises `EnvironmentApprovalError`.
  - `test_the_cli_resolves_a_github_response`:
    - write `[_entry()]` to a temp file;
    - `ado_approval_cli.main(["resolve-pull-request", "--query", f, "--merge-commit", MERGE_COMMIT, "--provider", "github", "--target-branch", "main", "--json"])` returns 0;
    - the stdout JSON is `{"pull_request_id": 42, "last_merge_source_commit": PR_HEAD_COMMIT}`.
  - `test_the_cli_needs_a_target_branch_for_github`: the same call without `--target-branch` returns 2.

- [ ] **Step 2: Run them and confirm they fail**

Run: `python -m pytest scripts/testing/approval/test_environment_approval.py -k GitHubPullRequestResolution -v`
Expected: FAIL with `ImportError: cannot import name 'github_pull_request_for_merge_commit'`

- [ ] **Step 3: Implement both functions and the CLI options**
- `resolve_pull_request` dispatches:
  - `azure_repos` goes to the existing `pull_request_for_merge_commit`, which ignores `target_branch`;
  - `github` goes to the new function.
- The CLI returns 2 when the provider is `github` and `--target-branch` is empty. It returns 2 through the same error path the module already uses.

- [ ] **Step 4: Run the whole approval module**

Run: `python -m pytest scripts/testing/approval/test_environment_approval.py -v`
Expected: all pass, including every existing Azure Repos resolution test

- [ ] **Step 5: Commit**

```bash
git add docs_studio_publish/ado_approval.py docs_studio_publish/ado_approval_cli.py scripts/testing/approval/test_environment_approval.py
git commit -m "Resolve the approving pull request on GitHub as well as Azure Repos"
```

---

### Task 5: The pipeline reads the host from the profile

**Files:**
- Modify: `scripts/approval/Resolve-ApprovedPullRequest.ps1`
- Modify: `azure-pipelines/governance-approval.yml`:
  - Validate: a new step, *Read the platform profile*, placed before *Collect changed paths* (around line 480);
  - the request-payload step (around lines 808-835);
  - the no-approval attestation step (around line 880);
  - Publish: *Resolve the pull request that produced this commit* (around lines 1262-1275).
- Modify: `docs/setup_checklist.md`, `docs/teams_approval_workflow.md`, and `README.md` (section "The governance repository").
- Test: `scripts/testing/approval/test_environment_approval.py`, class `PipelineWiringTest` (around line 600).

**Interfaces:**
- Consumes:
  - `python -m docs_studio_publish.platform get repository.host` and `get repository.api_url` (Task 2);
  - `python -m docs_studio_publish.platform pull-request-url` (Task 2);
  - `resolve-pull-request --provider --target-branch` (Task 4).
- Produces these pipeline variables, set by the Validate step *Read the platform profile*:
  - `repositoryHost`: `azure_repos` or `github`;
  - `pullRequestNumber`:
    - on GitHub, `$(System.PullRequest.PullRequestNumber)`;
    - otherwise, `$(System.PullRequest.PullRequestId)`;
    - empty on a non-pull-request build.

**What changes in the YAML:**
- **Validate.** The new step runs `platform get repository.host` against `$(governanceRoot)` and sets `repositoryHost` and `pullRequestNumber` with `##vso[task.setvariable]`. It must print no `task.logissue type=warning`: `test_validate_stage_result.py` enforces that.
- **The request-payload step.**
  - It uses `$(pullRequestNumber)` in place of `$(System.PullRequest.PullRequestId)`.
  - Its `$pullRequestUrl` comes from `platform pull-request-url`. That call passes `--number $(pullRequestNumber) --repository "$(Build.Repository.Name)" --collection-uri "$(System.TeamFoundationCollectionUri)" --project "$(System.TeamProject)"`, so it no longer hand-builds an Azure Repos link.
- **The attestation step** uses `$(pullRequestNumber)` in place of `$(System.PullRequest.PullRequestId)`.
- **Publish.**
  - The resolve step reads the host and the API URL from the profile.
  - It passes `-Provider`, `-ApiUrl`, `-Repository "$(Build.Repository.Name)"` and `-TargetBranch "$(Build.SourceBranch)"`.
  - It maps `GOVERNANCE_REPOSITORY_TOKEN: $(GOVERNANCE-REPOSITORY-TOKEN)` into `env` beside `SYSTEM_ACCESSTOKEN`.

**What changes in the script:**
- New parameters:
  - `[ValidateSet("azure_repos","github")] $Provider = "azure_repos"`;
  - `$ApiUrl`, `$Repository`, `$TargetBranch`;
  - `$GitHubToken = $env:GOVERNANCE_REPOSITORY_TOKEN`.
- `CollectionUri`, `Project` and `RepositoryId` become required only for `azure_repos`, checked in the script body.
- **The GitHub branch:**
  - It sends `GET "$($ApiUrl.TrimEnd('/'))/repos/$Repository/commits/$MergeCommit/pulls"`, with headers `Authorization: Bearer <token>`, `Accept: application/vnd.github+json` and `X-GitHub-Api-Version: 2022-11-28`.
  - It writes the response to the same `pull_request_query.json`.
  - It calls `resolve-pull-request --provider github --target-branch $TargetBranch`.
  - A missing token throws an error naming `GOVERNANCE-REPOSITORY-TOKEN` and saying it needs read access to the repository's pull requests.

- [ ] **Step 1: Write the failing wiring tests** in `PipelineWiringTest`
- Write `test_validate_reads_the_platform_profile_before_it_uses_a_pull_request_number`:
  - the step *Read the platform profile* exists;
  - its script contains `docs_studio_publish.platform get repository.host`;
  - it comes before every step whose script contains `pullRequestNumber`.
- Write `test_github_pull_requests_are_identified_by_their_number` (Review Focus 1):
  - the profile step's script contains both `System.PullRequest.PullRequestNumber` and `System.PullRequest.PullRequestId`;
  - no step after it references `System.PullRequest.PullRequestId` directly.
- Write `test_the_pull_request_link_comes_from_the_profile`:
  - the request-payload step contains `docs_studio_publish.platform pull-request-url`;
  - it does not contain `/_git/`.
- Write `test_publish_resolves_with_the_profile_host`:
  - the Publish resolve step contains `-Provider` and `-TargetBranch "$(Build.SourceBranch)"`;
  - its `env` maps `GOVERNANCE_REPOSITORY_TOKEN`.
- Write `test_the_resolve_script_supports_both_hosts`:
  - the `.ps1` text contains `ValidateSet("azure_repos","github")`, `/commits/$MergeCommit/pulls` and `GOVERNANCE-REPOSITORY-TOKEN`.

- [ ] **Step 2: Run them and confirm they fail**

Run: `python -m pytest scripts/testing/approval/test_environment_approval.py -k PipelineWiring -v`
Expected: the five new tests FAIL. The existing wiring tests pass.

- [ ] **Step 3: Make the YAML and script changes listed above**

- [ ] **Step 4: Update the docs**
- **`docs/setup_checklist.md`** gains a "Governance repository on GitHub" section with:
  - an Azure Pipelines GitHub service connection;
  - the secret `GOVERNANCE-REPOSITORY-TOKEN` in the publish variable group, a GitHub App installation token or a fine-grained token with read access to pull requests;
  - branch protection on `main` requiring the Azure Pipelines check;
  - `platform.yaml` set to `host: github` with both URLs.
- **`docs/setup_checklist.md`** also gains a "Corporate network" section (spec 6.6). It covers:
  - Python and npm installs: point them at an internal index or registry through `pip.conf` and `.npmrc`. The lock files are hash-checked, so a mirror cannot substitute a package.
  - Chrome for Testing: set `PUPPETEER_DOWNLOAD_BASE_URL`, or pre-provision Chrome on the agent.
  - Pandoc: install it from an internal package source.
  - Afterwards, `python -m docs_studio_publish.toolchain --verify --json` confirms what was installed.
- **`docs/teams_approval_workflow.md`** gets one paragraph: the approval authority is the same on both hosts, and only the pull-request lookup changes.
- **`README.md`**, section "The governance repository", names `platform.yaml` and the top-level `links` block.

- [ ] **Step 5: Run the approval tests and the warning-free Validate check**

Run: `python -m pytest scripts/testing/approval -v`
Expected: all pass, including `test_validate_stage_result.py`

- [ ] **Step 6: Commit**

```bash
git add scripts/approval/Resolve-ApprovedPullRequest.ps1 azure-pipelines/governance-approval.yml scripts/testing/approval/test_environment_approval.py docs/setup_checklist.md docs/teams_approval_workflow.md README.md
git commit -m "Take the repository host, pull-request number and link from the platform profile"
```

---

### Task 6: The governance repository's profile, links and GitHub pipeline sample

**Files** (all in `C:\dev\architecture\architecture-governance-method`, branch `feature/platform-profile`):
- Create: `governance:platform.yaml`.
- Modify: `governance:governance.yaml`. Add `platform: platform.yaml` under `paths`, with a one-line comment.
- Modify: `governance:config/publish.config.json`. Add a top-level `links` block.
- Create: `governance:pipelines/azure-pipelines.github.yml`.
- Modify: `governance:pipelines/azure-pipelines.yml`. Its header comment says it is the Azure Repos variant and names the GitHub one.
- Modify: `governance:docs/INTEGRATION_CONTRACT.md`. In the Backstage section, the URL templates now come from the shared `links` block.

**What goes in each:**
- **`platform.yaml`:** `format: platform-profile/1`, then `repository: {host: azure_repos, web_url: "", api_url: ""}`. Add a comment that an organization on GitHub sets `host: github` and both URLs.
  - `azure_repos` with empty URLs is valid (Task 2), so pull-request builds keep working before anyone edits the file.
- **`links`:**
  - The four keys from `LINK_TEMPLATE_KEYS`, all `""`.
  - A `notes` string giving one example per host with `<org>`, `<project>` and `<owner>` placeholders:
    - Azure Repos: `https://dev.azure.com/<org>/<project>/_git/<repository>?path=/{path}&version=GC{commit}`
    - GitHub: `https://<github-host>/<owner>/<repository>/blob/{commit}/{path}`
  - The Backstage section's own templates stay, as overrides.
- **`azure-pipelines.github.yml`:** identical to `azure-pipelines.yml`, except:
  - the toolchain resource is `type: github`, `name: <OWNER>/docs-studio-publish` and `endpoint: <GITHUB_SERVICE_CONNECTION>`;
  - the header says to use it when the toolchain repository is on GitHub, and to delete the other file once one is chosen.

- [ ] **Step 1: Make the four changes above**

- [ ] **Step 2: Check that the toolchain reads them**

Run (from the toolchain root):

```powershell
python -m docs_studio_publish.platform get repository.host --governance-root ..\architecture-governance-method
python -m docs_studio_publish.cli publish --target backstage --config ..\architecture-governance-method\config\publish.config.json --model ..\architecture-governance-method\artifacts\doc_system\catalog\model.v1.json --output-dir $env:TEMP\backstage-check
```

Expected:
- The first prints `azure_repos`.
- The second exits 0. With every template empty, no entity has `backstage.io/view-url`, as before.

- [ ] **Step 3: Run the full toolchain suite once, against the governance repository**

Run (from the toolchain root): `python scripts/verify.py --governance-root ..\architecture-governance-method --skip-diagrams`
Expected: exit 0. The report lists every phase, and the build passes the quality gate with the same warning count as before (3).

- [ ] **Step 4: Commit in the governance repository**

```bash
git add platform.yaml governance.yaml config/publish.config.json pipelines/azure-pipelines.github.yml pipelines/azure-pipelines.yml docs/INTEGRATION_CONTRACT.md
git commit -m "Name the repository host in a platform profile, and the link templates every target reads"
```

---

## After this plan

**On a real GitHub repository** built by Azure Pipelines, two things cannot be tested here:
- `System.PullRequest.PullRequestNumber` and `System.PullRequest.SourceCommitId` are populated;
- `refs/pull/<number>/merge` is the branch that the Publish stage's artifact download finds.

They are verified when the organization first sets up on GitHub (spec 6.8). The setup checklist from Task 5 lists the check.

**Next:** plan 2 (moving the tooling) and plan 3 (enterprise documents) can both start once
this plan lands. See the roadmap.
