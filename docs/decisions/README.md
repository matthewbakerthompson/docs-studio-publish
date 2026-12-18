# Decision Records

One file per decision that is worth defending later, named
`NNNN-short-title.md` and numbered in the order it was taken. A record is not
revised once accepted; a later record supersedes it and says so.

Not everything belongs here. Decisions that shape the system as a whole live in
[`../architecture.md`](../architecture.md), and a decision that needed its own
research pass may keep that research beside it — as
[`../sharepoint_site_publishing_research.md`](../sharepoint_site_publishing_research.md)
does. This directory is for choices narrow enough to state and justify on one
page.

| # | Decision |
|---|---|
| [0001](0001-pdf-export-engine.md) | Render PDF through `pagedjs-cli` |
| [0002](0002-python-dependency-pinning.md) | Pin Python dependencies with hashes, using pip alone |
| [0003](0003-non-production-publish-targeting.md) | Redirect a publish with command-line flags, and force the run non-production |
| [0004](0004-node-build-toolchain.md) | Pin the Node build toolchain in `package.json`, and keep the PDF engine out of it — sections 3 and 5 superseded by [0006](0006-rendered-diagrams-in-published-exports.md) |
| [0005](0005-evidence-retention-and-the-publication-register.md) | Answer evidence retention twice, and keep a publication register |
| [0006](0006-rendered-diagrams-in-published-exports.md) | Render diagrams into published exports, and govern the renderer but not its output |
| [0007](0007-governance-content-lives-in-its-own-repository.md) | Keep the governance content in its own repository, and read it through its manifest |
| [0008](0008-landscape-pages-for-wide-diagrams.md) | Give very wide diagrams a landscape page, in Word as sections and in the PDF as /Rotate |
| [0009](0009-the-publishing-build-confirms-approvals-itself.md) | The publishing build confirms approvals with Azure DevOps itself — which commit counts as last published is superseded by [0011](0011-an-upload-that-started-counts-as-published.md) |
| [0010](0010-the-register-is-continued-from-the-deployment-history.md) | Continue the publication register from the production deployment history, and name any run it says nothing about |
| [0011](0011-an-upload-that-started-counts-as-published.md) | Count a commit as published once the gate has let its upload start, and let publishes take turns |
