# SharePoint Tenant Verification Runbook

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

**Audience:** an operator with tenant access who did not build this system.

**Purpose:** the SharePoint site publishing path in this repository was built
and unit-tested against mocked transports. Six behaviours of Microsoft Entra
and SharePoint could not be settled that way, because only a real tenant
answers them. This runbook covers `verify-tenant`, the command that settles
them, one at a time, in dependency order, against a site you choose.

> **The verification tool itself has never run against a real tenant.** It is
> correct by inspection and covered by mocked tests. The first real run is also
> the first test of the tool. Run it against a scratch site, read the report
> rather than trusting the exit code alone, and expect to learn something about
> the tool as well as about the tenant.

**Related:** `docs/sharepoint_site_publishing_research.md` is the research this
verifies, including the `Superseded Conclusions` table and the list of what
remains unverified. Every assumption below cites a section of it.

---

## 1. What this command does and does not do

It does:

- acquire an app-only token for each audience the publisher uses
- resolve the target site and read its page collection
- create exactly one obviously-named scratch page, publish it, and update it
- read site navigation, add one scratch link, and optionally set the home page
- undo all of it, and report loudly with exact identities if it cannot
- report, per assumption, whether the tenant confirmed or refuted it, with
  evidence and a remedy

It does not:

- touch, read the content of, or modify any existing page
- write anything at all unless you pass `--write`
- print a token, an assertion, a secret, a private key, or a form digest
- publish governance content; it is not a substitute for a `publish` dry run

## 2. The six assumptions

| Id | Question | Research reference |
|----|----------|--------------------|
| A1 | Does Entra accept the client assertion as this code constructs it? Learn documents `PS256` with only `x5t#S256`; Q&A answers say Entra still locates the certificate by SHA-1 `x5t` and otherwise returns `AADSTS700027`. | section 6, "A documented contradiction worth knowing about" |
| A2 | Is `X-RequestDigest` required for bearer-authenticated app-only REST writes? Learn says fetch it from `_api/contextinfo`; practitioners say it is unnecessary. | section 3, "Form digest" |
| A3 | Does `SaveMenuState` reliably create navigation nodes that have no `Key`? | section 3, `navigation_api` table |
| A4 | Does SharePoint API `Sites.Selected` with a `manage` grant authorize `_api/web/navigation` and `_api/web/rootfolder`, or is `Sites.FullControl.All` required? | section 6, "Permissions for the REST operations" |
| A5 | Is `POST _api/web/rootfolder` with `X-HTTP-Method: MERGE` accepted on a modern communication site by an app-only certificate token? | section 3, "Setting the home page" |
| A6 | Does Graph `Sites.Selected` + `write` suffice for page create, publish, and update, or is `Sites.ReadWrite.All` needed? Practitioners report listing succeeding while content returns 401. | section 1, "How to tell whether Stage 1 is sufficient" |

Each assumption ends the run in one of five states:

| Status | Meaning |
|--------|---------|
| `confirmed` | The tenant behaved as the research assumed. Evidence names the request that proved it. |
| `refuted` | The tenant behaved differently. The report carries a diagnosis, a remedy, and usually a `recommended_config` fragment to paste into your config. |
| `inconclusive` | Something worked but did not settle the question. Read the evidence; a human decides. |
| `skipped` | Structurally untestable in this run — a client secret cannot reach REST at all, or you passed a `--skip-*` flag. |
| `not_reached` | An earlier phase failed, so the question was never asked. Not evidence of anything. |

`refuted` and `not_reached` are very different findings. Do not treat a run that
never got past the token phase as a verdict on assumptions 2 through 6.

## 3. Prerequisites

### 3.1 On the workstation

```powershell
python --version          # 3.11 or newer
python -m pip install --require-hashes -r requirements\build.txt
python -m pip install --require-hashes -r requirements\runtime.txt
python -m pip install --no-deps --no-build-isolation -e .
```

`requirements\runtime.txt` is enough: verification needs no Pandoc, no PDF
engine, no Node, and no built artifacts. It reads only the config file and the
credential. Use `requirements\dev.txt` instead if this is a full developer
workstation. Do not `pip install -e .` on its own — it resolves from ranges,
which is the behaviour the hash-checked lock files exist to remove.

### 3.2 Credential type determines how much you can verify

| Credential | What is reachable | What is skipped |
|------------|-------------------|-----------------|
| `client_secret` | Graph: token, site resolution, page list, page create/publish/update. A6 is answerable. | Every SharePoint REST phase, and therefore A1 through A5. Entra stamps a secret-issued app-only token `appidacr=1` and the SharePoint REST surface accepts only `appidacr=2`. The report says this explicitly rather than failing. |
| `certificate` | All phases. All six assumptions are answerable. | Nothing, unless you pass a `--skip-*` flag. |

If you only have a secret, run it anyway: it settles A6, which is the one that
blocks page publishing. Then get a certificate before verifying navigation.

### 3.3 Permissions to request from a tenant admin

The grants below, and the app registration and certificate behind them, are
portal work by someone who is probably not you.
[`setup_checklist.md`](setup_checklist.md#phase-1--identity-and-permissions)
orders them and names who can perform each one; this section is the detail
behind those items.

Ask for the *narrow* grants first. Establishing whether the narrow grant is
sufficient is the entire point of A4 and A6, and a run made with
`Sites.FullControl.All` proves nothing about the narrow case.

Microsoft Graph, application permission:

- `Sites.Selected` with admin consent, plus a per-site grant of the `write`
  role on the target site.

SharePoint API (only for a certificate credential, and only if you want A1–A5):

- `Sites.Selected` with admin consent, plus a per-site grant of the `manage`
  role on the target site.

Also required:

- a certificate uploaded to the app registration, if using certificate auth,
  and the matching PEM private key available on the machine
- your own permission to create and delete pages on the scratch site, so you
  can finish a cleanup the tool could not

Grant per-site roles **against the site id**, not the site name. Granting
against the name is the single most common cause of a grant that looks present
in the portal and behaves as absent. The `site-resolve` phase reports the exact
site id for this purpose; run once read-only and copy it from the report.

### 3.4 Configuration

The command reads the same `publishing.<target>` section as `publish`, by
default `publishing.sharepoint_site`. See `docs/publish_targets.md` for the
full field reference. The fields that matter here:

```json
{
  "publishing": {
    "sharepoint_site": {
      "tenant_id": "00000000-0000-0000-0000-000000000000",
      "client_id": "00000000-0000-0000-0000-000000000000",
      "site_url": "https://contoso.sharepoint.com/sites/gov-scratch",
      "credential_type": "certificate",
      "certificate": {
        "private_key_path": "C:\\certs\\governance-publisher.pem",
        "passphrase_env_var": "SHAREPOINT_CERT_PASSPHRASE",
        "assertion_algorithm": "RS256",
        "assertion_thumbprint_headers": "both"
      },
      "page_name_prefix": "gov-",
      "navigation_location": "quicklaunch",
      "navigation_api": "nodes"
    }
  }
}
```

Never paste a PEM into the config file; it would land in git. Use
`private_key_path`, or `private_key_env_var` on a build agent. For a client
secret, set `credential_type` to `client_secret` and put the secret in the
environment variable named by `credential_env_var`, default
`SHAREPOINT_CLIENT_SECRET`.

## 4. Choosing a scratch site

**Do not point this at the site that holds published governance content**, even
read-only. The write phases create and delete a page and a navigation link, and
a mistake there is a mistake against real content.

Create a site you own:

1. SharePoint admin centre, or Sites, then Create site, then Communication
   site. A communication site specifically: A5 asks about MERGE behaviour *on a
   modern communication site*, so verifying against a team site answers a
   different question.
2. Name it recognisably, for example `gov-scratch`. Note the URL.
3. Ask the admin for the two per-site grants in section 3.3 against this site.
4. Leave the default pages in place. The tool expects a handful and treats a
   large page collection as a signal that it is pointed at the wrong site.

If you already have a configured production section and only want to redirect
the run, use `--site-url` rather than editing the config:

```powershell
python -m docs_studio_publish.cli verify-tenant `
  --config .\config\publish.config.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch
```

The per-site grants must be against the scratch site, so this generally means
asking the admin for grants on both.

## 5. Running it

### Step 1: read-only, always first

```powershell
python -m docs_studio_publish.cli verify-tenant `
  --config .\config\publish.config.json
```

This creates nothing. It settles A1 outright, reports whether the SharePoint
audience issues a token at all, resolves the site, reads the page collection,
reads navigation, and fetches a form digest. Every write phase reports
`skipped` with the reason "this phase writes; re-run with --write". Read the
`site-resolve` evidence and confirm the site id is the site you meant.

Never skip this step. It is the cheapest way to find a wrong site id, a missing
grant, or a rejected assertion, and it costs nothing if it fails.

### Step 2: writes, on a scratch site you own

```powershell
python -m docs_studio_publish.cli verify-tenant `
  --config .\config\publish.config.json `
  --write --report .\artifacts\tenant_verification.json
```

This creates one page named `zz-tenant-check-<runid>` titled
`DO NOT USE - tenant verification scratch page`, publishes it, updates it, adds
one navigation link titled `DO NOT USE tenant check ...`, optionally sets the
home page, and then removes all of it.

### Narrowing the blast radius

| Flag | Effect | When to use |
|------|--------|-------------|
| `--skip-home-page` | Never changes the home page. A5 reports `skipped`. | The site has visitors, or a stakeholder is watching it. Changing the home page changes what every visitor sees, even for the seconds the run holds it. |
| `--skip-menu-state` | Never calls `SaveMenuState`. A3 reports `skipped`. | The site's navigation matters. `SaveMenuState` replaces the whole tree in one request, so it is the riskiest chrome operation here. |
| `--max-existing-pages N` | Refuses to write above `N` existing pages. Default 25. | Lower it to tighten the guard. |
| `--allow-populated-site` | Overrides the content guard. | Rarely, and only on a site you own. See section 6.2. |
| `--keep-scratch-page` | Leaves everything in place and exits 2. | You want to look at the rendered page. See section 8.3. |
| `--json` | Full report as JSON on stdout. | Pipelines. |
| `--report <path>` | Writes the full report as JSON, independently of `--json`. | Always, on a write run. Attach it to the ticket. |

### Equivalent script entry point

```powershell
python .\scripts\verify_sharepoint_tenant.py --config .\config\publish.config.json
```

A thin forwarder to the same subcommand, for pipelines that invoke scripts. It
accepts identical arguments.

### Exit codes

| Code | Meaning | What to do |
|------|---------|------------|
| 0 | Every reached phase passed and nothing was refuted. | Record the report. Apply any `recommended_config`. |
| 1 | A phase failed, or an assumption was refuted. | Read `actions`. This is a normal, useful outcome. |
| 2 | **Artifacts remain on the site.** | Stop and finish cleanup by hand from `cleanup.manual_cleanup`. See section 8. |

Exit 2 outranks exit 1: an incomplete cleanup is more urgent than a refuted
assumption.

## 6. The phase sequence

Phases run in this order. Each declares its dependencies and is not attempted
unless they passed, so a failure stops cleanly instead of cascading into a
series of misleading errors. A phase reported `not_reached` names the phase
that actually broke, not the intermediate one.

| # | Phase | Writes | Requires | What it proves | What its failure means |
|---|-------|--------|----------|----------------|------------------------|
| 1 | `graph-token` | no | — | Entra accepts the credential for the Graph audience. With a certificate, tries the configured assertion shape and then each documented alternative, settling **A1**. | Nothing downstream can run. The credential, app registration, clock, or assertion shape is wrong. |
| 2 | `sharepoint-token` | no | `graph-token` | Entra issues a token for the `https://<tenant>.sharepoint.com` audience. `skipped` for a client secret, which cannot reach REST at all. | REST is unreachable: A2–A5 become `not_reached`. Usually a missing SharePoint API permission, so the resource principal was never provisioned. |
| 3 | `site-resolve` | no | `graph-token` | `site_url` resolves to a Graph site id. **Reports the site id to quote when requesting per-site grants.** | The URL is wrong, or the site does not exist. Not a permission problem by itself. |
| 4 | `page-list` | no | `site-resolve` | The page collection is readable. Records that listing succeeded, which is what makes a later refusal on page content diagnosable as a permission problem rather than a credential problem. | The Graph per-site grant is missing or was made against the wrong site. Partial evidence against **A6**. |
| 5 | `site-guard` | no | `page-list` | The site looks like a scratch site rather than a governance site. Nothing is created before this passes. | You are pointed at a populated site. See section 6.2. |
| 6 | `page-create` | **yes** | `site-guard` | A page can be created with the configured Graph grant. First real evidence for **A6**. | A 401 or 403 here, after phase 4 succeeded, is the documented signature of a `write` grant the Pages API does not honour for writes. **A6 refuted.** |
| 7 | `page-publish` | **yes** | `page-create` | The publish action is authorized. More evidence for **A6**. | Create is allowed but publish is not; a narrower grant than expected. |
| 8 | `page-update` | **yes** | `page-publish` | A whole-canvas update is accepted, which is what a republish does. **Confirms A6.** | Content updates are refused; the grant covers creation only. |
| 9 | `navigation-read` | no | `sharepoint-token` | The certificate token is accepted by SharePoint REST and `_api/web/navigation` is readable. Necessary evidence for **A4**. | Either the token is not certificate-issued, or the SharePoint grant does not cover navigation. |
| 10 | `rest-digest` | no | `navigation-read` | `_api/contextinfo` returns a digest. It is a POST that changes nothing, so it runs read-only. The value is never recorded. | Rarely fails alone. If it does, the digest cannot be supplied where it is required. |
| 11 | `navigation-write-nodes` | **yes** | `navigation-read`, `page-create` | Creates one node via `_api/web/navigation/<location>`. Attempts it **without** `X-RequestDigest` first and retries with it only if refused, settling **A2** and confirming **A4** for navigation. | Navigation writes are refused. **A4 refuted**: escalate to `Sites.FullControl.All`. |
| 12 | `navigation-write-menu-state` | **yes** | `navigation-read`, `page-create` | Posts a keyless node through `SaveMenuState` **and reads navigation back** to check it exists, settling **A3**. | Either `SaveMenuState` refused the tree, or it returned success and created nothing. Both refute **A3**; keep `navigation_api` at `nodes`. |
| 13 | `home-page-read` | no | `sharepoint-token` | `_api/web/rootfolder` is readable, and records the current `WelcomePage` so it can be restored. | Web-level settings are not covered by the grant. Evidence against **A4**. |
| 14 | `home-page-set` | **yes** | `home-page-read`, `page-publish` | `POST _api/web/rootfolder` with `X-HTTP-Method: MERGE` **and a read-back** confirming `WelcomePage` actually changed, settling **A5**. | Refused, or accepted without effect. Both refute **A5**; set `set_home_page` to false and change the home page by hand. |
| 15 | `cleanup` | **yes** | always runs | Everything created was removed. | Artifacts remain. Exit 2. See section 8. |

Note phase 14's dependency on `home-page-read`: the home page is never changed
unless the tool holds a recorded value to put back.

### 6.1 What no phase can prove

The tool cannot verify what the page *looks like*. Whether the SharePoint text
web part keeps the HTML this repository generates — which tags survive its
sanitizer — is not reported by any API. The scratch page body contains a
labelled probe list for exactly this. To read it, run with
`--keep-scratch-page`, open the page, compare rendering against the labels,
then delete the page by hand.

### 6.2 The content guard

Before anything is created, `site-guard` refuses to continue if any of these
hold:

- **A page already exists whose name starts with the configured
  `page_name_prefix`** (default `gov-`). That prefix is the publisher's
  namespace, so a match means this site holds, or once held, real governance
  output.
- **The site holds more pages than `--max-existing-pages`** (default 25). A
  fresh communication site has a handful; a much larger collection means a real
  site.
- **Scratch pages from an earlier verification run are still present.** This is
  not a "wrong site" signal but a "previous cleanup did not finish" signal, and
  it must be resolved before a new run adds another.

The guard reports every blocker it found at once, with page names, rather than
stopping at the first.

`--allow-populated-site` overrides all three blockers, and the report records
`guard_overridden` plus the exact list under `overridden_blockers` so an
override is never silent. Prefer cleaning up leftovers to overriding them: a
leftover page means an earlier run could not finish, which is worth
understanding before adding another.

One refusal is **not** overridable by any flag: if a page already exists with
this run's scratch name, the run stops. The tool will not modify a page it did
not create. That cannot happen with a fresh run identifier, and if it does, a
re-run draws a new one.

## 7. Reading the report

Human-readable output lists each phase with its status and detail, then each
assumption with status, answer, evidence, diagnosis, and remedy, then any
recommended configuration, then a loud cleanup warning if one is needed.

`--json` and `--report` produce the full structure. The keys worth knowing:

| Key | Contents |
|-----|----------|
| `phases[]` | Per phase: `phase`, `status`, `writes`, `detail`, `evidence`, and on failure `error` plus the `diagnosis` drawn from it. |
| `assumptions[]` | Per assumption: `id`, `title`, `status`, `answer`, `evidence[]`, `diagnosis`, `remedy[]`, `recommended_config`. |
| `actions[]` | The ordered list of things to do, assembled from every refutation and failure. **Read this first.** |
| `recommended_config` | Config fragments the tenant's actual behaviour justifies. |
| `assertion_variants_tried[]` | Each assertion shape tried, accepted or not, with the redacted error. |
| `certificate_sha1` | SHA-1 thumbprint of the certificate actually loaded. Compare against the app registration when diagnosing `AADSTS700027`. |
| `form_digest` | `required` or `not required`, the settled answer to A2. |
| `cleanup` | `manual_cleanup_required`, and `manual_cleanup[]` with the exact identity of anything left behind. |
| `http_calls[]` | Method, URL, status, and a whitelisted header summary per request. Authorization is recorded as `bearer present`, and `X-RequestDigest` as `present`/`absent`. Values are never recorded. |
| `summary`, `exit_code` | Counts and the exit code. |

Nothing sensitive reaches the report. Private keys, tokens, assertions, digests,
and anything matching a JWT or a `Bearer` header are redacted from error
details and response bodies before they are stored, and only whitelisted
headers are logged at all.

## 8. Cleanup

### 8.1 Normal behaviour

Cleanup always runs, including after a mid-run failure, and undoes in a
deliberate order:

1. **Restore the home page** — before deleting the page it points at. A site
   whose home page is a deleted page is broken for every reader.
2. **Delete each navigation node this run created**, by id.
3. **Sweep for orphan nodes** by title, matching the scratch prefix and the
   scratch page URL. A node created through `SaveMenuState` may have no id the
   run ever saw, and an id-only cleanup would leave it behind.
4. **Delete the scratch page.**

Each step is attempted even if an earlier one failed, so one failure does not
strand the rest.

### 8.2 When cleanup fails

The run reports `CLEANUP INCOMPLETE`, exits 2, and lists each surviving item
with the identity and instructions you need:

- **Scratch page** — page name, page id, web URL. Delete via Site contents,
  then Site Pages, select the page, delete.
- **Navigation node** — location, node id, title prefix. Delete via Site
  settings, Navigation, or Edit on the quick launch, and remove the link whose
  title starts with `DO NOT USE tenant check`.
- **Home page** — the exact previous value to restore. Set it in site settings.

Do this before the next run. A leftover scratch page trips the guard, by design.

### 8.3 `--keep-scratch-page`

Everything is left in place, including a changed home page, and the run exits
2 with the same manual-cleanup list. Use it only to inspect rendering, and
delete the artifacts yourself immediately afterward.

## 9. Failure modes and what to do

The tool matches each error against a signature table and reports the finding,
the assumption it bears on, and a remedy. The table:

### Authentication

| Signature | Detected from | Assumption | Meaning and remedy |
|-----------|---------------|------------|--------------------|
| `entra_certificate_not_found` | `AADSTS700027`, "key was not found" | A1 | Entra could not locate the certificate from the assertion header, so the signature was never checked. A header-shape problem, not a key problem. The tool retries the other shapes automatically; if one works it recommends `assertion_thumbprint_headers`. Also compare `certificate_sha1` against the app registration. |
| `entra_assertion_rejected` | `AADSTS700024`, `AADSTS700021`, `AADSTS50027`, `invalid_client` | A1 | The JWT was refused before any permission was evaluated. Check `tenant_id` and `client_id`, which build the assertion's audience and issuer, and check the machine clock: the assertion carries `nbf` and `exp`. |
| `entra_secret_invalid` | `AADSTS7000215`, `AADSTS7000222` | — | The client secret is wrong or expired. Not one of the six assumptions. Re-issue it and update the environment variable. |
| `entra_application_unknown` | `AADSTS700016`, `AADSTS900023`, `AADSTS90002` | — | Entra does not recognise the application or the tenant. Check both ids and that the app exists in this tenant. |
| `entra_resource_principal_missing` | `AADSTS500011`, "resource principal named" | — | No service principal for the requested audience. For the SharePoint audience this usually means the app registration has no SharePoint API permission at all, so the resource was never provisioned. Hand the admin the audience from the phase evidence. |
| `entra_application_disabled` | `AADSTS7000112`, `AADSTS700231` | — | The service principal is disabled. Ask an admin to enable the enterprise application. |
| `graph_token_rejected` | `InvalidAuthenticationToken` | — | Graph rejected the token itself. The credential or tenant is wrong, not the permission. |

AADSTS codes are matched as whole codes. `AADSTS700021` will not be reported
for an `AADSTS7000215` failure, which is a real hazard given the shared prefix.

### Microsoft Graph pages

| Signature | Detected from | Assumption | Meaning and remedy |
|-----------|---------------|------------|--------------------|
| `graph_page_content_denied` | 401 or 403 on create, publish, or update, **after listing succeeded** | A6 | The documented signature of a `write` site grant the Pages API does not honour for writes. First confirm the grant includes `write` against the exact site id in the `site-resolve` evidence. If it does, quote this phase as evidence and escalate to tenant-wide `Sites.ReadWrite.All` with admin consent. |
| `graph_page_listing_denied` | 401 or 403 on `page-list` | A6 | Reading pages was refused, so nothing downstream is testable. The per-site grant is missing or was made against the wrong site — most often against the site name rather than the id. |
| `graph_site_not_found` | 404 on `site-resolve` | — | `site_url` is wrong or the site does not exist. The credential may be perfectly fine. |

### SharePoint REST

| Signature | Detected from | Assumption | Meaning and remedy |
|-----------|---------------|------------|--------------------|
| `sharepoint_rest_needs_certificate` | "Unsupported app only token" | A4 | The token was not issued from a certificate-signed assertion. Entra stamps a secret-issued token `appidacr=1`; REST accepts only `appidacr=2`. Switch `credential_type` to `certificate`. No permission change will fix this. |
| `sharepoint_rest_digest_required` | "security validation for this page is invalid", "invalid form digest", `-2130575251` | A2 | The digest is required on this tenant. The tool already retries with it and records `form_digest: required`. |
| `rest_navigation_denied` | 401 or 403 on a navigation phase | A4 | The certificate authenticated but navigation was refused. Navigation is a site management operation: confirm the SharePoint per-site grant is `manage` against this site id, then escalate to `Sites.FullControl.All` with admin consent. |
| `rest_rootfolder_denied` | 401 or 403 on a home-page phase | A4 | The web root folder, where the home page lives, is not covered by the grant. Same escalation path. |
| `rest_rootfolder_merge_rejected` | 400, 404, 405, 409, or 501 on `home-page-set` | A5 | The endpoint answered but refused the MERGE. The home page cannot be set this way on this site. Set `set_home_page` to false and change it by hand. |
| `menu_state_rejected` | 400, 403, or 500 on the `SaveMenuState` phase | A3 | `SaveMenuState` refused the tree. Node creation through MenuState is practitioner-attested rather than documented. Keep `navigation_api` at `nodes`. |

A `SaveMenuState` call that returns success but creates nothing produces no
error at all, so no signature fires. The phase catches it by reading navigation
back, and refutes A3 directly.

### Neither the tenant's fault nor an assumption

| Signature | Detected from | Meaning |
|-----------|---------------|---------|
| `throttled` | 429 | A capacity signal. The per-tenant bucket is shared with every other application. Retry later, off peak. Do not change permissions. |
| `transport_error` | Local transport failure | The request never reached Microsoft: proxy, DNS, or TLS. Nothing about tenant behaviour can be inferred. |

An unrecognised error is reported verbatim, redacted, with no diagnosis
attached. The tool does not guess.

## 10. What to hand a tenant admin

Send the JSON report, plus a request naming exactly one of these.

**Missing Graph per-site grant** (`graph_page_listing_denied`, or
`graph_page_content_denied` where the `write` role is genuinely absent):

> Application `<client_id>` needs the Microsoft Graph application permission
> `Sites.Selected` with admin consent, plus a per-site grant of the `write`
> role on site id `<the site id from the site-resolve phase>`. Please grant
> against that site id, not the site name.

**Graph escalation** (`graph_page_content_denied` with `write` confirmed
present):

> With `Sites.Selected` + `write` on site id `<id>`, listing pages succeeds and
> creating page content returns `<401/403>`. Attached report, phase
> `page-create`. This is the documented behaviour of the Pages API under a
> site-scoped write grant. We need the tenant-wide Microsoft Graph application
> permission `Sites.ReadWrite.All` with admin consent.

**Missing SharePoint API permission** (`entra_resource_principal_missing` on
the SharePoint audience):

> Application `<client_id>` needs the SharePoint API application permission
> `Sites.Selected` with admin consent. The tenant currently has no service
> principal for audience `<audience from the phase evidence>`, so no token can
> be issued for it.

**SharePoint escalation** (`rest_navigation_denied` or
`rest_rootfolder_denied` with `manage` confirmed present):

> With SharePoint `Sites.Selected` + `manage` on site id `<id>`, reading
> navigation succeeds and writing returns `<401/403>`. Attached report, phase
> `<phase>`. We need the SharePoint API application permission
> `Sites.FullControl.All` with admin consent.

**Certificate not found** (`AADSTS700027` on every assertion variant):

> Application `<client_id>` rejects our client assertion with `AADSTS700027`
> for all four documented header and algorithm combinations. The certificate we
> hold has SHA-1 thumbprint `<certificate_sha1 from the report>`. Please
> confirm that certificate is uploaded to the app registration and has not
> expired.

**Disabled application** (`entra_application_disabled`): ask for the enterprise
application to be enabled.

## 11. After a successful run

1. **Archive the report.** It is the only evidence of which grant was actually
   sufficient, and the answer will be asked for again at the next audit or
   permission review.
2. **Apply `recommended_config`.** Each fragment is justified by observed
   tenant behaviour, not by documentation. Common outcomes:
   `certificate.assertion_thumbprint_headers` if a non-default assertion shape
   was the one accepted; `navigation_api: nodes` if A3 was refuted;
   `set_home_page: false` if A5 was refuted.
3. **Update the research document.** Move each settled assumption from the
   unverified list in `docs/sharepoint_site_publishing_research.md` into
   `Superseded Conclusions`, citing the report date and tenant.
4. **Confirm the scratch site is clean.** Site Pages should contain no page
   named `zz-tenant-check-*`, and the quick launch no link titled `DO NOT USE
   tenant check *`.
5. **Re-verify when anything changes** — a new certificate, a changed grant, a
   different site, a tenant migration. The answers are tenant state, not
   universal facts.

## 12. What the tool cannot judge for you

- **Whether the tenant's answer is acceptable.** The tool reports that
  `Sites.FullControl.All` is required. Whether your organisation will grant a
  tenant-wide full-control permission to a documentation publisher is a
  security decision.
- **Whether the rendered page is good enough.** No API reports what the text
  web part's sanitizer kept. Only your eyes on the page settle that.
- **Whether one site's answer generalises.** Site-scoped grants and site
  templates vary. A result from a communication site is not a result for a team
  site or a hub-associated site.
- **Whether an intermittent failure was throttling or a permission.** A 429 is
  a capacity signal, but a tenant under load can produce timeouts that look
  like other things. Re-run before escalating.
- **Whether the tool itself is right.** It has never run against Microsoft's
  real endpoints. If a result looks implausible, verify by hand — Graph
  Explorer, or a REST call from a browser session — before quoting it to an
  admin.

## 13. Certificate lifecycle and rotation

**Audience:** whoever holds the publishing credential. You do not need to have
read the rest of this document.

A certificate credential is the only part of this system with an expiry date
attached to it, and the failure mode is unusually unhelpful: publishing works
perfectly every day until the date, and then stops. Nothing in Entra warns a
service principal, and nothing in SharePoint does either.

### 13.1 What expiry actually breaks

If `credential_type` is `certificate`, an expired certificate stops **all**
publishing to `sharepoint_site`, not only the chrome operations. Both the Graph
audience and the SharePoint REST audience mint their tokens from the same
credential, so when it dies both die.

The tool checks `notAfter` before signing and refuses with a message naming the
expiry date, rather than letting the token endpoint return an opaque `AADSTS`
code. That is a good error. It is still an error, and it arrives on the day the
publish was supposed to happen.

If `credential_type` is `client_secret`, no certificate is involved and none of
this applies — but read section 13.3 before concluding that is the wrong place
to be.

### 13.2 Knowing before it happens

Three surfaces, in increasing order of how likely they are to reach a person.

**On every publish and dry run.** Inside `certificate.expiry_warning_days`
(default 30) the run prints a warning on stderr, carries it in the `warnings`
list of the result, records the expiry date in `target.credential_expiry` in
publish evidence, and raises an Azure DevOps build warning so it appears in the
run summary rather than only in the log. `--fail-on-credential-warning` turns
that warning into exit code 5.

**On demand or on a schedule.** `check-credential` needs no model, no package,
and no network:

```powershell
python -m docs_studio_publish.cli check-credential `
  --config .\config\publish.config.json
```

| Exit | Meaning |
|------|---------|
| 0 | Healthy, or a client secret whose expiry this tool cannot see. |
| 1 | Already expired. Publishing is broken now. |
| 4 | The credential could not be read at all. Not a pass. |
| 5 | Inside the warning window. Rotate. |

`--warning-days 90` asks the forward-looking question — "would this be a problem
in a quarter" — without changing the configured window.

**Be honest about what this is.** A warning printed by a build that goes green
is not monitoring. Nobody reads a successful build's log, and the Azure DevOps
warning annotation is one line on a run that says "succeeded". Two of the three
surfaces above are log lines, and inside this repository that is the honest
limit of what can be built: this code only runs when someone runs it.

What turns it into monitoring is a **scheduled run that fails**, because a
failed run emails somebody and a warning on a green run does not.
`azure-pipelines/credential-expiry-check.yml` is that: weekly, `always: true`
so it runs in quiet weeks too, no secret and no network, and it exits non-zero
at 45 days — wider than the publish-time window on purpose, because registering
the replacement needs a tenant admin and that is the step that slips.

**It is not imported until someone imports it.** A YAML file in the repository
is not a schedule; create the pipeline in Azure DevOps pointing at it, and set
the failure notification to whoever owns the credential. Until that happens,
everything in this section is still a log line.

The alternative that needs nothing from this repository is an Entra
app-registration credential expiry alert, or an Azure Monitor rule against the
app registration. That is better still, because it survives this pipeline being
retired and it covers client secrets, whose expiry `check-credential` cannot
see. Run both, or run that one.

### 13.3 Choosing a deployment shape first

Rotation is only a recurring cost if a certificate is the right answer, and for
a regulated environment that is a real decision rather than a formality.
Certificate auth needs a **private key reachable by whatever runs the publish**.
On a Microsoft-hosted agent that means the key is materialized at run time from
a pipeline secret or a secure file, which puts a copy of the key on a machine
you do not own for the length of the run. Three legitimate shapes:

| Shape | What it costs | What it buys |
|---|---|---|
| **Self-hosted agent, key in a controlled location** | An agent to run and patch. | The key never leaves infrastructure you control, and the file permissions are yours to set. Point `certificate.private_key_path` at a machine-scoped path. |
| **Key Vault plus a managed identity** | Key Vault, a managed identity, and a pipeline step that fetches the PEM into `certificate.private_key_env_var` at run time. | Central rotation, an access log on every retrieval, and no long-lived secret in the pipeline. The strongest option, and the most setup. |
| **Stay on `client_secret`** | Site navigation and the home page become a one-time manual task for a site owner. | No private key anywhere, and no rotation runbook to follow. |

**The third option is a real choice, not a fallback.** A client secret covers
*every page operation*: create, update, publish, all of it. What it cannot do is
write the site's quick launch and set the home page, because those go through
the SharePoint REST surface, which refuses app-only tokens issued from a secret.
Both of those are **one-time site setup**, and both take a site owner about five
minutes in the browser. Every generated page already carries its own anchor
navigation in the page body — that was a deliberate design constraint, precisely
so that readers are never dependent on site chrome — so a site with no quick
launch links is fully navigable.

So the question is not "certificate or degraded publishing". It is: *is
automating two one-time clicks worth introducing a private key, a place to keep
it, and a rotation obligation into a regulated environment?* For many
organizations the answer is no, and choosing `client_secret` with
`navigation_mode: "in_page"` and `set_home_page: false` is the smaller, more
defensible system. Choose the certificate when the site chrome must be
reproducible from the model — for instance when several sites are managed and
hand-configuration would drift — not because it sounds more secure.

If you take the third option, stop here. The rest of this section does not apply
to you, and section 13.2's honest note still does: a client secret also expires,
this tool cannot see when, and Entra is where that has to be tracked.

### 13.4 Rotating, with no outage

The whole procedure rests on one fact: **an app registration may hold several
certificates at once**, and Entra locates the right one by the thumbprint in the
assertion header. Old and new are valid simultaneously, so there is a window in
which either works and the cutover is not a coordinated moment.

Budget **at least two weeks** end to end, because step 2 involves a tenant
admin and that is the step that slips.

**Step 1 — generate the replacement.** Same procedure as the original, in
`docs/sharepoint_site_publishing_research.md` under "Generating and registering
the certificate". Name the file so the two are distinguishable at a glance:

```powershell
$cert = New-SelfSignedCertificate `
  -Subject "CN=EA Governance Publisher" `
  -CertStoreLocation "Cert:\CurrentUser\My" `
  -KeyExportPolicy Exportable `
  -KeySpec Signature `
  -KeyLength 2048 `
  -KeyAlgorithm RSA `
  -HashAlgorithm SHA256 `
  -NotAfter (Get-Date).AddYears(1)

Export-Certificate -Cert $cert -FilePath .\ea-governance-publisher-2027.cer
$password = Read-Host -AsSecureString "PFX password"
Export-PfxCertificate -Cert $cert -FilePath .\ea-governance-publisher-2027.pfx -Password $password
openssl pkcs12 -in .\ea-governance-publisher-2027.pfx -out .\ea-governance-publisher-2027.pem -nodes

$cert.Thumbprint   # write this down; it is how you will confirm the cutover
```

Keep the `CERTIFICATE` block in the PEM. Both thumbprints are then computed from
the file, nothing has to be configured by hand, and `check-credential` can read
the expiry date. Delete the `.pfx` once converted.

**Step 2 — register it alongside the current one. Do not remove anything.**
Entra admin center → App registrations → the app → Certificates & secrets →
Certificates → Upload certificate, and upload the new `.cer`. The portal should
now list **two** certificates with different thumbprints and different expiry
dates. Confirm the new thumbprint matches what step 1 printed.

This is the step that needs someone else, and nothing after it is blocked by
anything but you.

**Step 3 — the overlap window.** From the moment the new certificate is
registered until the old one is removed, both are valid. Nothing has changed for
the running system: it is still presenting the old key, and that still works.
Use the window rather than rushing through it. Verify the new credential against
a scratch site before you point production at it:

```powershell
python -m docs_studio_publish.cli verify-tenant `
  --config .\config\publish.config.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch
```

with `certificate.private_key_path` temporarily pointed at the new PEM, or —
better, because it needs no edit to a tracked file — with a redirected publish
dry run:

```powershell
python -m docs_studio_publish.cli dry-run --target sharepoint_site `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch
```

A run that acquires a token has proved the new certificate is registered
correctly and the key parses. `certificate_sha1` in the `verify-tenant` report
names the certificate actually loaded, which is what to compare against the
portal if `AADSTS700027` appears.

**Step 4 — cut over.** Replace what the configuration points at:

- `certificate.private_key_path` — overwrite the PEM file at the configured
  path, or repoint the path. Overwriting is the smaller change and needs no
  config edit.
- `certificate.private_key_env_var` — update the pipeline secret, secure file,
  or Key Vault entry.

The next token acquisition uses the new key. There is nothing to restart and no
window in which neither works, because the old certificate is still registered.

Confirm it took effect before going further:

```powershell
python -m docs_studio_publish.cli check-credential `
  --config .\config\publish.config.json
```

The reported `not_valid_after` must be the **new** date. If it still shows the
old one, the file or the secret did not actually change and step 5 would take
production down.

**Step 5 — remove the old certificate.** Only after step 4 is confirmed. Entra
admin center → the same Certificates list → delete the row whose thumbprint
matches the *old* certificate. Then delete the old PEM from wherever it was
stored, and from anywhere it was copied during the rotation.

Leaving the old certificate registered is not harmless. It is a credential that
still authenticates, that nobody is monitoring, and that will be found in an
access review as an unexplained second key.

**Step 6 — record it.** Note the new thumbprint and expiry date wherever
credentials are tracked, and set a reminder for eleven months, not twelve.

### 13.5 What breaks if the window is missed

If the certificate expires before a replacement is registered, this is what
happens, in order.

**Publishing stops immediately and completely** for `sharepoint_site` under
certificate auth. Both audiences fail, so pages, navigation, and the home page
all fail together. The error names the expiry date and the remedy, so at least
the diagnosis costs nothing.

**The governed pipeline's `Publish` stage fails.** The document-library
`sharepoint` target uses a client secret and is unaffected, so the document
bundle still uploads; the site pages do not. Content that has been approved sits
approved and unpublished.

**Nothing is lost and nothing is corrupted.** Already-published pages stay
exactly where they are and readers see no change. This is an outage of the
*publishing path*, not of the published content — which is worth saying out
loud, because it means the recovery is unhurried and there is no reason to cut
corners on step 2.

**Recovery is the same procedure with the overlap removed**, which is why the
overlap is worth protecting: there is no longer a working credential to fall
back to while the admin gets round to the upload, so the outage lasts exactly as
long as that request takes. Generate, register, repoint, verify. Expect it to
take as long as the tenant admin takes.

**The one-line workaround while you wait** is to switch
`credential_type` to `client_secret` and set `navigation_mode` to `in_page` and
`set_home_page` to `false`. Page publishing resumes immediately; only the chrome
stays stale until the certificate is back. If that workaround feels like the
obviously right answer, re-read section 13.3 — you may be running a certificate
you do not need.

### 13.6 Checklist

- [ ] New certificate generated, PEM includes the `CERTIFICATE` block, `.pfx` deleted
- [ ] New `.cer` uploaded; the app registration lists **two** certificates
- [ ] New thumbprint matches what generation printed
- [ ] New credential proved against a scratch site during the overlap
- [ ] PEM file or CI secret repointed at the new key
- [ ] `check-credential` reports the **new** `not_valid_after`
- [ ] Old certificate deleted from the app registration
- [ ] Old PEM deleted from disk and from every copy made during rotation
- [ ] New thumbprint and expiry recorded; reminder set for eleven months

## 14. Related documentation

- `docs/sharepoint_site_publishing_research.md` — the research this verifies,
  including certificate generation and registration
- `docs/sharepoint_publish_runbook.md` — SharePoint publishing setup
- `docs/publish_targets.md` — target reference and configuration fields
- `docs/decisions/0003-non-production-publish-targeting.md` — why a scratch
  publish is a command-line flag rather than a config edit
- `docs/operations_guide.md` — day-to-day operations
