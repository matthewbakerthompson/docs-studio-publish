# Publishing The Governance Site Directly To SharePoint

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

Research record for the decision to publish the browsable governance site as
real SharePoint pages rather than as HTML files in a document library.

Researched 2026-08-31 against live Microsoft Learn documentation. Every claim
below is either cited or explicitly marked as unverified. Nothing here was
tested against a live tenant, because this repository has no credentials.

> **Revision, 2026-08-31, same day.** Sections 3, 5, and "What A Tenant Admin
> Must Do" were rewritten after a decision to add certificate-based
> authentication. The earlier version of this record concluded that site
> navigation and the site home page were *permanent manual steps*. That is no
> longer true: both are now automated, conditional on a certificate credential.
> Section 1's permission guidance was also restaged. See
> [Superseded conclusions](#superseded-conclusions) for the exact statements that
> changed.

## Summary Of Findings

Direct publishing of modern SharePoint pages via API **is achievable and is
generally available in Microsoft Graph `v1.0`**.

The permission ask is **staged**: request Graph `Sites.Selected` plus a
site-scoped `write` grant first, and escalate to the tenant-wide
`Sites.ReadWrite.All` only if page content operations fail. Section 1 describes
the exact symptom that tells the two apart.

Two things Graph does **not** give us:

* **Site chrome navigation** (quick launch / top nav) and the **site home page**
  are not in Graph at all. The SharePoint REST alternative works, but only with a
  **certificate-signed** app-only token; a client secret is rejected outright.
  Both are now implemented behind `credential_type: "certificate"`.
* **Arbitrary HTML/CSS fidelity.** Page content goes into text web parts, whose
  HTML is sanitized. The existing site's stylesheet, layout classes, and search
  script cannot travel with it.

The consequence for design: re-render governance content into the sanitized
subset, always carry navigation inside page content as anchors, and treat the
site chrome as an additive improvement for tenants that permit a certificate
credential.

## 1. Microsoft Graph `sitePage` API

**Status: generally available in `v1.0`, in all cloud instances**, including US
Government L4, US Government L5 (DOD), and China operated by 21Vianet.

* [Microsoft Graph API for SharePoint Pages is now generally
  available](https://devblogs.microsoft.com/microsoft365dev/microsoft-graph-api-for-sharepoint-pages-is-now-generally-available/)
* [sitePage resource
  type](https://learn.microsoft.com/en-us/graph/api/resources/sitepage?view=graph-rest-1.0)

### Endpoints

| Operation | Method and path | Success | Least-privilege application permission |
|-----------|-----------------|---------|----------------------------------------|
| List pages | `GET /sites/{site-id}/pages` | `200` | `Sites.Read.All` |
| Get page | `GET /sites/{site-id}/pages/{page-id}/microsoft.graph.sitePage` | `200` | `Sites.Read.All` |
| Create page | `POST /sites/{site-id}/pages` | `201` | `Sites.ReadWrite.All` |
| Update page | `PATCH /sites/{site-id}/pages/{page-id}/microsoft.graph.sitePage` | `200` | `Sites.ReadWrite.All` |
| Publish page | `POST /sites/{site-id}/pages/{page-id}/microsoft.graph.sitePage/publish` | `204` | `Sites.ReadWrite.All` |
| Update one web part | `PATCH /sites/{site-id}/pages/{page-id}/microsoft.graph.sitePage/webParts/{webpart-id}` | `200` | `Sites.ReadWrite.All` |

Sources:
[create](https://learn.microsoft.com/en-us/graph/api/sitepage-create?view=graph-rest-1.0),
[update](https://learn.microsoft.com/en-us/graph/api/sitepage-update?view=graph-rest-1.0),
[publish](https://learn.microsoft.com/en-us/graph/api/sitepage-publish?view=graph-rest-1.0),
[list](https://learn.microsoft.com/en-us/graph/api/basesitepage-list?view=graph-rest-1.0),
[webPart update](https://learn.microsoft.com/en-us/graph/api/webpart-update?view=graph-rest-1.0).

### Permissions: the staged ask

This is the section to hand to a tenant admin. The ask is deliberately staged so
the large grant is only requested if the small one is demonstrably insufficient.

#### Stage 1 — request `Sites.Selected`

On the app registration, add **Microsoft Graph → Application permissions →
`Sites.Selected`** and grant admin consent.

`Sites.Selected` grants **nothing on its own**. It is a two-step model: the scope
makes the app *eligible* for site-scoped access, and a separate per-site grant
actually confers it
([Overview of Selected permissions in OneDrive and
SharePoint](https://learn.microsoft.com/en-us/graph/permissions-selected-overview),
[Understanding Resource Specific Consent for Microsoft Graph and SharePoint
Online](https://learn.microsoft.com/en-us/sharepoint/dev/sp-add-ins-modernize/understanding-rsc-for-msgraph-and-sharepoint-online)).

Grant the site, once, with either of these:

```http
POST https://graph.microsoft.com/v1.0/sites/{site-id}/permissions
Content-Type: application/json

{
  "roles": ["write"],
  "grantedToIdentities": [
    { "application": { "id": "{client-id}", "displayName": "EA Governance Publisher" } }
  ]
}
```

```powershell
Grant-PnPAzureADAppSitePermission `
  -AppId "<client-id>" `
  -DisplayName "EA Governance Publisher" `
  -Site "https://contoso.sharepoint.com/sites/architecture-governance" `
  -Permissions Write
```

The available roles are `read`, `write`, `manage`, and `fullcontrol`. Performing
the grant itself requires a tenant global admin, or an operator app holding
`Sites.FullControl.All`; the PnP cmdlet documents Graph **delegated**
`Sites.FullControl.All` for the operator. The grant is a one-time administrative
action, not something the publisher does.

#### How to tell whether Stage 1 is sufficient

Run `docs-studio-publish dry-run --target sharepoint_site`, then a publish. The
diagnostic signature of an insufficient `Sites.Selected` is very specific:

| What you observe | What it means |
|---|---|
| `GET /sites/{id}/pages` returns `200` and the dry-run plan resolves creates and updates, **and** `POST /sites/{id}/pages` or `PATCH .../microsoft.graph.sitePage` returns `401` or `403` | The credential and the site grant are working. The Pages API is not honouring the site-scoped grant for page content. **Escalate to Stage 2.** |
| Page listing itself returns `403` | The per-site grant is missing or was made against a different site. Re-run the grant against the exact `site-id` and re-check. Do not escalate yet. |
| Page listing returns `401` with `InvalidAuthenticationToken` | The token is wrong, not the permission. Check `tenant_id`, `client_id`, and the credential. |

The implementation detects the first row for you: the pages client records
whether the listing succeeded, and a subsequent `401`/`403` on a write produces
an error that says listing worked, names the `write` role to re-check, and names
`Sites.ReadWrite.All` as the escalation. That is the message to quote when asking
for Stage 2, because it is evidence rather than a guess.

#### Stage 2 — escalate to `Sites.ReadWrite.All`

For create, update, and publish, the documentation lists application
`Sites.ReadWrite.All` as the least privileged permission and says **"Not
available"** for higher-privileged alternatives. `Sites.Manage.All` is therefore
not an accepted scope for these operations, and `Sites.Selected` is not listed in
the table at all.

**Be honest with the security reviewer about what this is.**
`Sites.ReadWrite.All` is **tenant-wide read/write across every SharePoint site
and every OneDrive for Business in the tenant**. It is not scoped to the
governance site and cannot be scoped down. It will, and should, attract review.
Compensating controls worth offering:

* A dedicated app registration used for nothing else, so the grant's blast radius
  is one credential you can revoke independently.
* A certificate credential rather than a secret, so the credential cannot be
  copied out of an environment variable (section 6).
* `dry-run` in the pipeline before `publish`, which reads but never writes, so the
  change set is reviewable before the grant is exercised.
* `page_name_prefix`, which namespaces every generated page, so the publisher can
  only collide with its own output.

#### Why the escalation may be necessary

Practitioners report app-only `Sites.Selected` listing pages successfully but
returning `401` when reading or writing page content:

* [Can't Access SharePoint Modern Pages Content via App-Only
  Authentication](https://learn.microsoft.com/en-us/answers/questions/2242720/cant-access-sharepoint-modern-pages-content-via-ap)
* [sp-dev-docs issue 9637](https://github.com/SharePoint/sp-dev-docs/issues/9637)
  reports `Sites.Selected` application permission behaving inconsistently across
  pages in the same site.

**Unverified:** whether `Sites.Selected` plus a per-site `write` grant works for
`POST /sites/{id}/pages` in a current tenant. The documentation does not say it
does; community reports say it does not. This is exactly why the ask is staged
rather than decided in advance.

### Resource shape

Create and update take a `sitePage` body. The shape that matters here:

```json
{
  "@odata.type": "#microsoft.graph.sitePage",
  "name": "gov-standard-app-01.aspx",
  "title": "APP-01 Application ownership must be defined",
  "pageLayout": "article",
  "showComments": false,
  "showRecommendedPages": false,
  "titleArea": { "layout": "plain", "showPublishedDate": false },
  "canvasLayout": {
    "horizontalSections": [
      {
        "layout": "oneColumn",
        "id": "1",
        "emphasis": "none",
        "columns": [
          {
            "id": "1",
            "width": 12,
            "webparts": [
              { "id": "<deterministic guid>", "innerHtml": "<p>...</p>" }
            ]
          }
        ]
      }
    ]
  }
}
```

Facts that shape the implementation:

* `@odata.type` **must** be present in the body or the request fails to parse.
* `pageLayout` values are `microsoftReserved`, `article`, `home`,
  `unknownFutureValue`. `article` is the right one for a content page.
* A created page is a **draft**. It is invisible to readers until the `publish`
  action is called. The create response shows
  `"publishingState": { "level": "checkout", "versionId": "0.1" }`.
* `PATCH` **cannot do partial `canvasLayout` updates**. The documentation is
  explicit: "A content of the entire page layout needs to be provided, the
  update function doesn't support partial updates." So an update rewrites the
  whole page body. That is convenient for us: the generator owns the page.
* `name` is **not** in the list of updatable properties. The `.aspx` file name is
  effectively immutable identity. Renaming a page means delete and recreate.
* Only 14 Microsoft web parts plus the text web part are accepted on create and
  update. Anything else fails.

### Text web part

`textWebPart` has exactly two properties: `id` and `innerHtml`
([reference](https://learn.microsoft.com/en-us/graph/api/resources/textwebpart?view=graph-rest-1.0)).
In a `canvasLayout` body a web part is recognised as a text web part by having
`innerHtml` and no `webPartType`.

**Unverified:** whether the `id` of a web part inside a create payload may be
any GUID we choose, or must be a specific text-web-part component GUID. The
Microsoft example uses `6f9230af-2a98-4952-b205-9ede4f9ef548` for the text web
part; third-party examples use arbitrary GUIDs such as
`11111111-1111-1111-1111-111111111111` and report success. The implementation
uses the Microsoft-documented `6f9230af-…` GUID as the web part `id`, because
that is the only value that appears in first-party documentation.

## 2. HTML Fidelity

Modern SharePoint sanitizes web part HTML. The mechanism is documented for SPFx
property metadata and is the same pipeline: a property marked `isHtmlString` is
searchable, gets link fixup, and has **unsafe HTML removed**
([integrate web part properties with
SharePoint](https://learn.microsoft.com/en-us/sharepoint/dev/spfx/web-parts/guidance/integrate-web-part-properties-with-sharepoint)).

**Microsoft does not publish an allowlist of surviving tags.** This is the single
biggest documentation gap in this research, and it means the exact rendered
result cannot be known until it is tried in the tenant.

What is well attested by practitioners:

* Block structure survives: `p`, `h2`–`h6`, `ul`, `ol`, `li`, `blockquote`, `hr`.
* Inline formatting survives: `strong`, `em`, `a href`.
* **Tables survive.** Multiple practitioners render `table`/`thead`/`tbody`/
  `tr`/`th`/`td` into a text web part. Column widths need a `colgroup` with
  inline `style="width:N%"` on each `col` to be respected
  ([Power Platform community
  thread](https://community.powerplatform.com/forums/thread/details/?threadid=4cd50041-aa99-48e5-8f22-d4016369b53a)).
* Scripts, event handlers, and embedded forms are stripped. This is the point of
  the sanitizer.

What does **not** survive, or is unverified:

* **No external stylesheet.** There is nowhere to put one. Every visual affordance
  in the existing `site` target that depends on `assets/site.css` — cards, stat
  tiles, severity badges, definition-list grids — has no effect.
* **`class` attributes are pointless** even if they survive, because no
  stylesheet defines them.
* **`<h1>` should not be used.** The page title area renders the page heading.
  Body headings start at `<h2>`.
* **`<code>` is unverified.** The text web part is now CKEditor 5 based
  ([GA announcement
  FAQ](https://devblogs.microsoft.com/microsoft365dev/microsoft-graph-api-for-sharepoint-pages-is-now-generally-available/)),
  which has an inline-code feature, but whether `<code>` survives the server-side
  sanitizer is not documented. The implementation avoids it and uses `<strong>`
  for identifiers.
* **`colgroup` inline `style` is unverified** against a current tenant. If it is
  stripped, tables fall back to automatic column widths, which is a cosmetic
  loss only.

Conclusion for design: **the existing rendered HTML cannot be reused.** It has to
be re-rendered into a conservative subset. The link structure and the model
shaping are reusable; the presentation layer is not.

## 3. Navigation

**Graph has no site navigation API.** There is no quick launch or top navigation
resource in `v1.0` or `beta`. This is the gap the task description anticipated,
and it is real.

The SharePoint REST alternative works and is well attested, though undocumented
on Microsoft Learn:

* `GET  /_api/navigation/MenuState` — read the whole menu tree, with node keys.
* `POST /_api/navigation/MenuState?StartingNodeTitle='Quick launch'` — read a
  named tree.
* `POST /_api/navigation/SaveMenuState` — write the tree. Body is
  `{ "menuState": { "StartingNodeKey": "...", "Nodes": [...] } }`.
* `StartingNodeKey` `1025` is quick launch / left navigation, `1002` is top /
  global navigation.
* Node-level operations also exist: `_api/web/navigation/quicklaunch`,
  `.../quicklaunch/removelink(id)`.

Sources:
[Edit SharePoint Quicklaunch with
SaveMenuState](https://techcommunity.microsoft.com/discussions/sharepointdev/edit-sharepoint-quicklaunch-with--apinavigationsavemenustate/1486862),
[stackexchange 315478](https://sharepoint.stackexchange.com/questions/315478/how-to-simply-remove-quicklink-navigation-using-power-automate-rest-api),
[pnp/powershell issue
2708](https://github.com/pnp/powershell/issues/2708).

Node-collection endpoints are the better-attested way to *create* a link:

* `GET  /_api/web/navigation/quicklaunch` — list the left-navigation nodes.
* `GET  /_api/web/navigation/topnavigationbar` — list the top-navigation nodes.
* `POST` to either with
  `{"__metadata": {"type": "SP.NavigationNode"}, "Title": ..., "Url": ..., "IsExternal": false}`
  to add a node.
* `POST .../quicklaunch({id})` with `X-HTTP-Method: DELETE` to remove one.

Sources for the node collections:
[Add Quick Launch link using REST](https://www.c-sharpcorner.com/article/add-quick-launch-link-in-sharepoint-2013-site-using-rest-api/),
[Working on navigation using REST](https://rmanimaran.wordpress.com/2014/11/12/sharepoint-2013-working-on-navigation-using-rest-api/).

### The credential blocker

**A `Sites.Manage.All` app-only token cannot do it, and neither can any
client-secret token.** SharePoint's own REST and CSOM endpoints reject app-only
tokens that were issued with a client secret. Microsoft Learn states it directly:

> In Entra ID when doing app-only you must use a certificate to request access to
> SharePoint CSOM/REST API's
>
> — [Granting access via Entra ID
> App-Only](https://learn.microsoft.com/en-us/sharepoint/dev/solution-guidance/security-apponly-azuread)

and, on using anything else:

> No, all other options are blocked by SharePoint Online and will result in an
> Access Denied message.

The mechanism is the `appidacr` token claim: `1` for client-secret, `2` for
certificate-based client assertion. SharePoint REST accepts only `2` and returns
`Unsupported app only token` otherwise, regardless of how the scopes are
configured
([Microsoft Q&A
5939982](https://learn.microsoft.com/en-us/answers/questions/5939982/urgent-adf-webactivity-sharepoint-rest-api-app-onl),
[stackoverflow
58063585](https://stackoverflow.com/questions/58063585/how-to-access-sharepoint-online-api-with-v1-azure-ad-application-and-client-cred)).
Graph does not enforce this, which is why the existing document-library upload
works with a secret.

Three additional consequences:

1. The scope needed would be a **SharePoint** application permission
   (`Sites.FullControl.All` or `Sites.Manage.All` on the *SharePoint* API), not a
   Graph permission. They are separate grants on the app registration.
2. This repository originally authenticated only with a client secret from
   `SHAREPOINT_CLIENT_SECRET`. Supporting navigation meant adding
   certificate-based client-assertion auth: a new credential type, a certificate
   lifecycle, and a place to store the private key. That is now implemented; see
   section 6.
3. Setting the site **home page** has the same problem. It is a SharePoint REST
   operation, not a Graph one.

### Setting the home page

Well attested, though not on Learn:

* Read: `GET /_api/web?$select=WelcomePage` returns the page relative to the web
  root, for example `SitePages/Home.aspx`
  ([stackexchange 310547](https://sharepoint.stackexchange.com/questions/310547/how-to-find-the-home-page-of-a-site-i-want-to-use-the-rest-api-or-the-classic-i)).
* Write: `POST /_api/web/rootfolder` with `X-HTTP-Method: MERGE`, `IF-MATCH: *`,
  and body `{"__metadata": {"type": "SP.Folder"}, "WelcomePage": "SitePages/gov-index.aspx"}`
  ([stackexchange 271996](https://sharepoint.stackexchange.com/questions/271996/set-make-homepage-rest-api),
  [gist 756b8bd4](https://gist.github.com/JLRishe/756b8bd448b794d6d4a56122dea34bda)).

### Form digest

Learn's guidance for cloud-hosted callers using OAuth is to retrieve the form
digest from `POST /_api/contextinfo` and send it as `X-RequestDigest` on writes
([complete basic operations using SharePoint REST
endpoints](https://learn.microsoft.com/en-us/sharepoint/dev/sp-add-ins/complete-basic-operations-using-sharepoint-rest-endpoints)).
Several practitioners report bearer-authenticated writes succeeding without it.
**Unverified** which is true for app-only certificate tokens today. The
implementation fetches the digest once per client and sends it on every write:
harmless if redundant, required if not.

### The design answer

Navigation is carried **inside page content** as plain anchors in a text web
part, always, in every mode except `none`. This is exactly the constraint the
existing `site` target already solved for document libraries, and the same
reasoning applies: readers must be able to move between pages without depending
on anything a tenant policy can remove.

Site chrome is then **additive**. `navigation_mode: "site_chrome"` renders the
identical in-page anchors *and* writes the chrome, so enabling it does not change
a single page byte and cannot move the approval digest. If the chrome write
fails, readers still have working navigation.

Because chrome is additive rather than substitutive, it can be refused cleanly
rather than degraded silently. Requesting `site_chrome` or `set_home_page` with
`credential_type: "client_secret"` is a configuration error, raised at
**dry-run** time, whose message names the `appidacr` mechanism and offers both
remedies. A publish that quietly skipped the chrome would report success while
leaving the site unchanged, which is worse than failing.

### Ownership: what the tool will and will not delete

Navigation is idempotent, and node ownership is decided **by URL, not by title**.
A node is considered this tool's own only if the last segment of its URL is one
of the generated page names. A hand-made link a site owner added called
"Standards" that points somewhere else is counted, reported as a foreign node,
and never touched. Re-running with unchanged navigation issues no writes at all.

Two navigation strategies are implemented and selected by `navigation_api`:

| `navigation_api` | Mechanism | Why it exists |
|---|---|---|
| `nodes` (default) | Delete owned nodes, then `POST` the desired nodes in order | Node creation through the collection endpoint is the better-attested path. |
| `menu_state` | One `POST /_api/navigation/SaveMenuState` replacing the whole tree | Sets the exact ordered tree in a single call and preserves foreign nodes verbatim. |

**Unverified:** whether `SaveMenuState` reliably *creates* nodes that have no
`Key`. MenuState is attested as a read-write round trip, but a
[pnp/powershell issue](https://github.com/pnp/powershell/issues/2708) suggests
the working pattern is to add nodes first and then use `SaveMenuState` to order
them. That is why `nodes` is the default and `menu_state` is opt-in.

## 4. Scale

The catalog is a small number of pages — low hundreds — but it is not one
request. The exact figure is one page per principle, standard and pattern, plus a
landing page, three section indexes, and a page per domain; `dry-run` reports it.
The numbers below are worked through at roughly that scale, and the conclusion
holds for any catalog of this order.

### Cost model

SharePoint Online throttles on **resource units**, not requests. Documented
per-app-per-tenant limits
([how to avoid getting throttled or blocked in SharePoint
Online](https://learn.microsoft.com/en-us/sharepoint/dev/general-development/how-to-avoid-getting-throttled-or-blocked-in-sharepoint-online)):

| Window | Tenant licence count | Limit (resource units) |
|--------|----------------------|------------------------|
| 1 min  | 0–1,000 | 1,250 |
| 1 min  | 1,001–5,000 | 2,500 |
| 1 min  | 50,000+ | 6,250 |
| 24 h   | 0–1,000 | 1,200,000 |
| 24 h   | 50,000+ | 6,000,000 |

A single-item query costs 1 resource unit; multi-item queries cost 2. Microsoft's
own estimate is to assume an average of 2 resource units per request and halve
the limit to get a request rate, so roughly **600 requests/minute** on the
smallest tenant band.

A full republish costs, in the worst case, one list call plus one write plus one
publish call per page — so roughly twice the page count, a few hundred requests.
That is well inside a single minute's budget even on the smallest band. **Throttling is not a design
constraint at this scale, but it must still be handled**, because SharePoint can
throttle for reasons unrelated to our volume — other apps share the same tenant
bucket.

### Handling throttling

* Retry on `429` and `503`, honouring `Retry-After`. Throttled requests still
  count against the quota, so aggressive retries make things worse.
* **SharePoint Online does not support IETF `RateLimit` headers.** The Learn
  guidance says so explicitly and tells applications not to depend on them. (One
  widely-read third-party benchmark claims to have observed `RateLimit-Limit:
  1250` from SharePoint; the Learn documentation contradicts it. Treated as
  unreliable and not depended on.)
* Decorate traffic with a `User-Agent` of the form
  `NONISV|<CompanyName>|<AppName>/<Version>` for an enterprise application.
  Learn states decorated traffic is prioritized over undecorated traffic.

### Batching

Graph `$batch` accepts **at most 20 sub-requests**; the 21st is rejected with
"Number of requests inside batch exceed the limit"
([JSON
batching](https://learn.microsoft.com/en-us/graph/json-batching?tabs=http)).
Batching does **not** reduce resource unit cost — each sub-request is evaluated
individually against throttling limits, and a batch can return `200` overall
while individual entries return `429`. Batches are not transactional and
sub-requests may execute in any order.

**Unverified:** whether `POST /sites/{id}/pages` and the `publish` action behave
correctly inside `$batch`. Page create/publish involves check-in/check-out state,
and ordering inside a batch is not guaranteed, so a create and its publish cannot
safely share a batch. Given that a few hundred sequential requests fits
comfortably in budget, **batching buys nothing here and adds a real correctness
risk.** The implementation issues sequential requests.

### Idempotent update story

`GET /sites/{site-id}/pages` returns all pages, paginated, sorted by `name`
ascending, and supports `$select`, `$filter`, `$top`. Since `name` is immutable
identity and cannot be changed by `PATCH`, the reliable algorithm is:

1. List all pages once, projecting `id`, `name`, `title`, `webUrl`,
   `publishingState`. Follow `@odata.nextLink`.
2. Build a name → page index. **Compare case-insensitively**, because SharePoint
   file names are case-insensitive and a case-varying duplicate would be a
   collision, not a new page.
3. Name present → `PATCH` with the complete `canvasLayout`. Name absent → `POST`.
4. `publish` after either, if the config says to publish rather than leave drafts.

**Do not** use `$filter=name eq '...'` per page: that is one extra call per page
for information a single list call already has.

**Known bug to be aware of:** `$expand=canvasLayout` and `$expand=webParts` on
`sitePage` return HTTP 500 `generalException` for some pages in some tenants
([sp-dev-docs issue 9637](https://github.com/SharePoint/sp-dev-docs/issues/9637),
still open at time of research). The implementation therefore never expands
`canvasLayout` when listing. It does not need to: the generator is the source of
truth for page content, so it overwrites rather than diffs.

## 5. Alternatives Compared

| Approach | What it needs from a tenant admin | Fidelity | Verdict |
|----------|-----------------------------------|----------|---------|
| **Graph `sitePages`** | Entra app + Graph `Sites.Selected` with a site-scoped `write` grant, escalating to `Sites.ReadWrite.All`. Client secret is fine. | Real SharePoint pages, sanitized HTML subset, no custom CSS. | **Chosen for page content.** GA in `v1.0`, works with a secret, documented and supported. |
| **SharePoint REST `_api/web/navigation`, `_api/web/rootfolder`** | Same app plus a **certificate** credential and a *SharePoint* API application permission. | The only way to set site chrome navigation and the home page. | **Chosen for site chrome only**, as an additive layer. Not used for page content: see the row below. |
| SharePoint REST `_api/sitepages` for page content | Same app plus a certificate credential and SharePoint API application permissions. | Slightly higher — direct `CanvasContent1` control. | Rejected. Learn documents no canonical property list for `/_api/sitepages/pages`; payloads are reverse-engineered from browser dev tools. Fragile for a governed system, and it would make a certificate mandatory for everyone. |
| SPFx web part | Tenant app catalog, a packaged solution deployed and approved, a build toolchain (Node/gulp), and a release process for the solution itself. | Highest — full React UI, real search, custom CSS. | Rejected for now. Best reader experience, but it makes governance content depend on a second deployment pipeline and a tenant-level app approval. Revisit only if page fidelity proves unacceptable. |
| Single page embedding everything | Same as Graph sitePages. | One enormous page. | Rejected. The whole catalog on one page has no deep links, so a standard cannot be cited by URL. Citability is a functional requirement for governance. |
| Document library HTML (current `site`) | A library and upload permission. Rendering depends on the tenant's **Browser File Handling** setting. | Full CSS and JavaScript, *if* the tenant permits it. | Retained, but not as the reader-facing site. When Browser File Handling is `Strict`, HTML downloads instead of rendering, which is exactly the failure the user reported. Keep it for offline preview, air-gapped review, and archival. |

### Why Graph sitePages, stated plainly

It is the only option that is generally available, first-party documented,
works with the credential type already in use, and produces pages a reader
navigates in the intranet rather than files a reader downloads. The cost is
presentation fidelity, and for a governance catalog — which is text, tables, and
links — that cost is acceptable.

The document library path remains necessary and is not replaced: DOCX and PDF are
genuinely files that people download, print, and attach to audit evidence. That
is what `publishing.sharepoint` continues to do.

## 6. Certificate Credentials

Needed only for the SharePoint REST operations in section 3. Page publishing
works with a client secret and always will; a certificate is not a prerequisite
for using this tool.

### The two token audiences

A token minted for `https://graph.microsoft.com` is **not** accepted by
`https://{tenant}.sharepoint.com/_api/...`, and vice versa. The resource is
selected by the `scope` parameter at the token endpoint:

| Target | `scope` |
|---|---|
| Microsoft Graph | `https://graph.microsoft.com/.default` |
| SharePoint REST | `https://{tenant}.sharepoint.com/.default` |

The SharePoint audience is the **tenant host**, not the site path. One credential
serves both; two tokens are acquired and cached separately, keyed by resource.

### The client assertion

`client_credentials` with a JWT signed by the certificate's private key
([Microsoft identity platform certificate
credentials](https://learn.microsoft.com/en-us/entra/identity-platform/certificate-credentials)):

```
POST https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token
grant_type=client_credentials
client_id={client-id}
scope={resource}/.default
client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer
client_assertion={signed JWT}
```

The JWT's `aud` is the token endpoint URL, `iss` and `sub` are the client id,
and `jti` is a fresh GUID per request. Lifetime here is ten minutes.

**A documented contradiction worth knowing about.** Learn's current example shows
`alg: PS256` and only `x5t#S256` (base64url SHA-256 of the certificate's DER).
Multiple Microsoft Q&A answers state that Entra still locates the certificate by
its **SHA-1** `x5t` and returns `AADSTS700027 — The key was not found` when only
`x5t#S256` is sent
([Q&A 2245020](https://learn.microsoft.com/en-us/answers/questions/2245020/how-to-use-sha256-instead-of-sha1-for-azure-app-re),
[Q&A 5858985](https://learn.microsoft.com/en-us/answers/questions/5858985/does-aad-support-sha256-x5t-s256-thumbprint-in-azu)).
The implementation therefore sends **both** `x5t` and `x5t#S256` and defaults to
`RS256`, with `assertion_algorithm: "PS256"` available if a tenant demands it.
**Unverified** which behaviour the target tenant exhibits; sending both is the
only choice that works either way.

### Where the private key comes from

Two sources are supported, and one was deliberately declined.

| Source | Config | Why |
|---|---|---|
| **PEM file** | `certificate.private_key_path` | Primary. Works identically on a Windows workstation and a Linux build agent. If the file also contains the `CERTIFICATE` block, both thumbprints are computed from it and no thumbprint needs configuring — the least error-prone setup. |
| **Environment variable holding the PEM** | `certificate.private_key_env_var` | For CI. Azure DevOps secure variables and GitHub secrets inject secrets as environment variables, matching the existing `credential_env_var` convention. Raw PEM or base64-encoded PEM is accepted, because base64 survives variable mangling. |
| **Windows certificate store** | *not supported* | Declined. It is Windows-only, and this tool must behave identically on a Linux build agent; `cryptography` has no store backend, so it would need a new native dependency; and a machine-bound key cannot be exercised by the mocked-transport tests, so the code path would ship unverified. An operator who keeps keys in the store should export a PFX and convert it to PEM. |

There is deliberately **no config key that can hold key material inline**, so a
PEM cannot be pasted into `publish.config.json` and committed.

An encrypted key is supported through `certificate.passphrase_env_var`, which
names the environment variable holding the passphrase.

### Keeping the key out of logs, errors, and plans

* The key is loaded **lazily**, on first token acquisition. Validation and the
  dry-run plan never open the file.
* The credential and the loaded-key wrapper override `__repr__` to print only the
  source, and raise `TypeError` from `__getstate__`, which blocks `pickle`,
  `copy`, and `deepcopy`.
* Structured error details carry **paths and environment variable names only**.
  `SharePointCertificateError` says so in its own docstring, because those dicts
  are serialized into CLI output and publish evidence.
* The target descriptor that reaches plans and evidence comes from the
  credential's `describe()`, which reports `private_key_source` as
  `file:<path>` or `env:<VARIABLE NAME>` and reads nothing.
* Tests generate a real RSA key and assert its PEM text appears in neither the
  dry-run plan, the publish result, the evidence file, nor any error dict.

### Generating and registering the certificate

Self-signed is appropriate: Entra uses the certificate only to verify a
signature, so there is no chain to validate and no CA involved.

```powershell
# 1. Create a self-signed certificate in the current user's store.
$cert = New-SelfSignedCertificate `
  -Subject "CN=EA Governance Publisher" `
  -CertStoreLocation "Cert:\CurrentUser\My" `
  -KeyExportPolicy Exportable `
  -KeySpec Signature `
  -KeyLength 2048 `
  -KeyAlgorithm RSA `
  -HashAlgorithm SHA256 `
  -NotAfter (Get-Date).AddYears(1)

# 2. Export the public certificate to upload to the app registration.
Export-Certificate -Cert $cert -FilePath .\ea-governance-publisher.cer

# 3. Export the key pair, then convert to PEM for this tool.
$password = Read-Host -AsSecureString "PFX password"
Export-PfxCertificate -Cert $cert -FilePath .\ea-governance-publisher.pfx -Password $password
openssl pkcs12 -in .\ea-governance-publisher.pfx -out .\ea-governance-publisher.pem -nodes

$cert.Thumbprint   # the SHA-1 thumbprint the app registration will display
```

To register: **Entra admin center → App registrations → your app → Certificates
& secrets → Certificates → Upload certificate**, and upload the `.cer`. The
portal shows the SHA-1 thumbprint; it should match `$cert.Thumbprint`.

Store the `.pem` somewhere only the publishing identity can read it — a
machine-scoped path such as `C:\ProgramData\ea-governance\`, or a CI secret — and
point `certificate.private_key_path` or `certificate.private_key_env_var` at it.
Delete the `.pfx` once converted.

### Expiry and rotation

`New-SelfSignedCertificate` defaults to one year unless `-NotAfter` says
otherwise. Entra does not warn a service principal about expiry, and nothing in
SharePoint does either.

**What breaks when it expires:** only the SharePoint REST operations. Page
create, update, and publish go through Graph and are unaffected by the *audience*
but not by the *credential* — if `credential_type` is `certificate`, an expired
certificate stops **all** publishing, because both audiences use the same
credential. This tool checks `notAfter` before signing and fails with a clean
error naming the expiry date rather than letting the token endpoint return an
opaque `AADSTS` code.

Rotation, with no outage:

1. Generate a new certificate as above, at least a week before expiry.
2. Upload the new `.cer` to the app registration. **An app registration may hold
   several certificates at once**, and Entra matches on the thumbprint in the
   assertion header, so both are valid simultaneously.
3. Replace the PEM file or the CI secret. The next publish uses the new key.
4. Delete the old certificate from the app registration.

A tenant that wants a shorter blast radius can issue a 90-day certificate and
rotate on a schedule; nothing in this tool depends on the lifetime.

The four steps above are the shape of it. The operational runbook — advance
warning, the `check-credential` command, which deployment shape to choose, how
to verify the new key during the overlap, and what breaks if the window is
missed — is section 13 of
[`sharepoint_tenant_verification.md`](sharepoint_tenant_verification.md).
Follow that when actually rotating; this section is the research behind it.

### Permissions for the REST operations, which are not the Graph ones

The SharePoint REST navigation and home-page calls need a **SharePoint API**
application permission, granted separately from the Graph permissions in section
1. `Sites.Selected` also exists on the SharePoint API surface and takes the same
per-site grant.

Navigation and the home page are **site management** operations, not content
writes, so the `write` role that suffices for pages is very likely insufficient.
Request the `manage` role on the site grant, and be ready for
`Sites.FullControl.All` if site-scoped grants are not honoured for web-level
settings.

**Unverified**, and stated plainly because it determines the size of the ask:
whether `Sites.Selected` on the SharePoint API with a `manage` grant is accepted
for `_api/web/navigation` and `_api/web/rootfolder`. Learn does not document the
mapping from these endpoints to site roles. The implementation distinguishes the
two failure modes for you: a token-type rejection says "issued from a client
secret", and anything else at `401`/`403` says the certificate authenticated and
names the permission to escalate.

## Superseded Conclusions

The following statements from the first version of this record are **no longer
correct**. They are listed explicitly because other documentation was written
from them.

| Superseded statement | Correct statement |
|---|---|
| "Site chrome navigation then becomes a documented one-time manual step for a site owner." | Navigation is automated via `_api/web/navigation` (or `SaveMenuState`) when `credential_type` is `certificate` and `navigation_mode` is `site_chrome`. It remains manual only for client-secret setups. |
| "Optionally set the generated Overview page as the site home page. Also manual, for the same reason." | Automated via `POST _api/web/rootfolder` with `set_home_page: true`, under the same certificate condition. |
| "That is a five-minute task done once, versus a certificate lifecycle." | The certificate lifecycle was accepted. Section 6 documents it. |
| "`navigation_mode 'site_chrome'` is rejected on purpose." | `site_chrome` is supported. It is rejected only when combined with `credential_type: "client_secret"`, and the error explains why. |
| "It needs one application permission, `Sites.ReadWrite.All`." | The ask is staged: Graph `Sites.Selected` plus a site-scoped `write` grant first, `Sites.ReadWrite.All` as the documented fallback. Site chrome additionally needs a SharePoint API permission with a `manage` grant. |
| "Rejected. Certificate lifecycle is a real operational cost" (SharePoint REST row of the alternatives table) | Still true for *page content*, which stays on Graph. Not true for site chrome, where REST is the only option and is now used. |

## What Could Not Be Verified

Listed separately because it matters more than the parts that worked.

1. **Nothing was executed against a tenant.** No credentials exist in this
   repository; `tenant_id`, `client_id`, and `site_url` are empty.
2. **The exact sanitizer allowlist for `innerHtml`.** Undocumented by Microsoft.
   The chosen HTML subset is conservative but the rendered result is unconfirmed.
   Specifically unconfirmed: `<code>`, `<colgroup>` with inline `style`, and
   whether `<table>` retains borders without a stylesheet.
3. **Whether an arbitrary GUID is accepted as a text web part `id`** on create.
4. **Whether `Sites.Selected` suffices** for page create and update.
5. **Whether the `publish` action is required** when `promotionKind` is `page`
   rather than `newsPost`. Documentation says a created page is a draft; it does
   not state whether a non-news page is visible to readers before publish. The
   implementation calls `publish` explicitly, which is correct in either case.
6. **Whether `POST /pages` and `publish` are safe inside `$batch`.** Avoided.
7. **Actual throttling behaviour** in the target tenant, including whether other
   applications are already consuming the shared per-tenant bucket.
8. **Whether Entra accepts the client assertion as constructed.** Both `x5t` and
   `x5t#S256` are sent and `RS256` is used, which covers the documented
   contradiction in section 6, but no token has been minted against a real
   tenant. The assertion's signature is verified in tests against the generating
   certificate, which proves the bytes are well formed and nothing more.
9. **Whether `X-RequestDigest` is required** for bearer-authenticated app-only
   REST writes. It is always sent.
10. **Whether `SaveMenuState` creates keyless nodes.** `navigation_api: "nodes"`
    is the default for this reason.
11. **Whether SharePoint API `Sites.Selected` with a `manage` grant authorizes**
    `_api/web/navigation` and `_api/web/rootfolder`, or whether
    `Sites.FullControl.All` is needed.
12. **Whether `POST /_api/web/rootfolder` with `X-HTTP-Method: MERGE` is accepted
    on a modern communication site** by an app-only certificate token. The
    endpoint is attested for interactive and add-in callers.

## What A Tenant Admin Must Do

Steps 1–5 are all that page publishing needs. Steps 6–8 are only for site chrome
automation and can be declined without losing the portal — pages carry their own
navigation.

1. Register an Entra ID application, or reuse the one already used for document
   library upload.
2. Grant **Microsoft Graph application permission `Sites.Selected`** with admin
   consent, then grant this application the **`write`** role on the target site
   (section 1, Stage 1). Escalate to `Sites.ReadWrite.All` only on the evidence
   described in "How to tell whether Stage 1 is sufficient".
3. Create the target SharePoint site (a communication site is the right template
   for a read-mostly governance catalog) and record its URL.
4. Store the client secret in the environment variable named by
   `credential_env_var`, and leave `credential_type` as `client_secret`.
5. Run `dry-run`, review the plan, then `publish`. Readers now have a browsable
   site reachable by direct link, with in-page navigation.

Only if the quick launch and the site home page should also be managed
automatically:

6. Generate a certificate and upload it to the app registration (section 6),
   then set `credential_type` to `certificate` and fill in the `certificate`
   section.
7. Grant the **SharePoint API** application permission (`Sites.Selected`, or
   `Sites.FullControl.All` if site-scoped grants are not honoured for web
   settings) and grant the application the **`manage`** role on the site.
8. Set `navigation_mode` to `site_chrome` and, if wanted, `set_home_page` to
   `true`. Put a calendar reminder before the certificate's expiry date.
