# Inherited reference documents — superseded, retained for provenance

The documents in this folder came with the starter corpus CardWorks inherited
from another organization's architecture method. They describe **that
organization's** operating model, not CardWorks governance.

They are kept because the corpus CardWorks is adopting was derived from them,
and an auditor asking where a standard came from is entitled to see the source.
They are not kept as guidance.

## Do not read these as requirements

Nothing in this folder is in force at CardWorks. In particular these documents
describe a two-path operating model — "Path A — Permitting" against "Path B —
Standards-Assured Fast Path" — and the **"Fast path" terminology is retired**.
The flag that decided routing is now called `is_key_control`, which is the name
the downstream risk system uses, and it appears to readers as **Key control**.

The content of these documents has deliberately **not** been rewritten. Editing
inherited history to match current language would destroy the thing they are
retained for. Read them as a record of what was inherited, and read
`docs/EAFoundations/Standards/` for what CardWorks actually requires.

## What is here

| Document | Was at | Describes |
| --- | --- | --- |
| `standards_planning.md` | `docs/EAFoundations/Reference/` | The inherited standards programme plan, including the conditional governance model |
| `standards_planning2.md` | `docs/EAFoundations/Reference/` | A second revision of the same plan |
| `standards_blog_post.md` | `docs/EAFoundations/Reference/` | Narrative explaining the two-path model to a general audience |
| `standards_schema.md` | `docs/EAFoundations/Standards/` | The inherited standards-library field schema |
| `standards_library_data_model.md` | `docs/EAFoundations/Standards/` | The inherited data model behind that schema |

## What was removed, and the assessment that was wrong

An earlier revision of this file recorded that `docs/EAFoundations/Reference/`
held two single-file HTML applications plus a data file, and that they were
"working reader-facing UI" left in place deliberately. **That assessment was
wrong about `principles_standards_patterns_hub.v1.html` and
`principles_standards_patterns_hub.v1.data.json`, and they have been removed.**

They were not working. They carried a frozen snapshot of 94 standards and 3
patterns against a real corpus of 100 and 12 — missing INT-13, INT-14, SEC-14
through SEC-17, and PAT-004 through PAT-012 — and they still used the retired
"Fast-path" GOV-07 title that this file says is withdrawn. The generator that
produced them, `scripts/build_principles_standards_patterns_hub_data.py`, was
never carried into this repository, so there was no way to refresh them and
nothing failed when they drifted. Nothing in the build, the pipeline, the tests
or the documentation read them.

They are recoverable from git history if the plan changes. The better fix is to
render a hub from `artifacts/doc_system/catalog/model.v1.json`, which is the
only catalog in this repository that cannot go stale, rather than to restore a
checked-in snapshot. See
[`inherited_system_comparison.md`](../../inherited_system_comparison.md).

## What was deliberately left where it was

`fast_path_architecture_hub.v1.html` is still in `docs/EAFoundations/Reference/`.
It keeps its filename even though the filename carries the retired term; whether
to archive it, regenerate it, or delete it is a separate decision that has not
been taken.

`standards_planning3.md` is also still in `Reference/`. It belongs to the same
inherited planning series as `standards_planning.md` and `standards_planning2.md`
in this folder, so archiving it too would be consistent, but it was left in place
pending a decision rather than swept up.

## One consequence worth knowing

`standards_schema.md` and `standards_library_data_model.md` used to sit under
`docs/EAFoundations/Standards/`, which the publication approval gate treats as a
governed content path. They no longer do, so editing them no longer requires
governance approval. That is the intended reading of "archived": they are not
publishable CardWorks content, and asking an approver to sign off on a change to
another organization's history would make the approval mean less, not more.
