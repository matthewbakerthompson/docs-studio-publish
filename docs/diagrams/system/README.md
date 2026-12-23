# Architecture governance diagrams

Drawn from [`governance-system.yaml`](governance-system.yaml), a Terrane
sketch, and two Mermaid sequences, [`approval-sequence.mmd`](approval-sequence.mmd)
and [`minor-change-sequence.mmd`](minor-change-sequence.mmd). Edit those
files, then regenerate. Don't edit the pictures.

The same files are in `docs/diagrams/system/` of both architecture-governance-method
and docs-studio-publish, because the system spans the two. Change them in one
and copy the folder to the other.

## Views

| View | Shows |
|---|---|
| [System context](governance-system--system-context.svg) ([PNG](governance-system--system-context.png)) | People, the built systems, and what passes between them |
| [Change and approval](governance-system--change-and-approval.svg) ([PNG](governance-system--change-and-approval.png)) | Who edits, reviews and approves a change in Azure DevOps today, and the planned check of sign-offs against the intake's Approvals list |
| [Intake and editorial review (planned)](governance-system--intake-and-review.svg) ([PNG](governance-system--intake-and-review.png)) | A Word submission through the check and the editors' rounds to a draft pull request: the intake site, the flows, the intake pipeline |
| [Adoption, ARB and minor changes (planned)](governance-system--adoption-and-minor.svg) ([PNG](governance-system--adoption-and-minor.png)) | The SVP's review, landing the sign-offs, ARB's decision, and the one-editor route for minor changes |
| [Word intake: full route (planned)](approval-sequence.svg) ([PNG](approval-sequence.png)) | The full route in order: drawing a submitted sketch, the editorial rounds, the EA check before the SVP, the SVP's three answers, ARB's decision recorded by hand against the submission (Mermaid) |
| [Word intake: minor change (planned)](minor-change-sequence.svg) ([PNG](minor-change-sequence.png)) | The minor route in order, and the move to the full route when the requirements change or the record is still in the baseline (Mermaid) |
| [Governance consumers](governance-system--governance-consumers.svg) ([PNG](governance-system--governance-consumers.png)) | What each downstream system receives |
| [Azure DevOps and identity](governance-system--platform-and-identity.svg) ([PNG](governance-system--platform-and-identity.png)) | What has to be configured in Azure DevOps, Entra ID, SharePoint and Purview |

## The pictures

### System context

![System context](governance-system--system-context.png)

### Change and approval

![Change and approval](governance-system--change-and-approval.png)

### Intake and editorial review (planned)

![Intake and editorial review](governance-system--intake-and-review.png)

### Adoption, ARB and minor changes (planned)

![Adoption, ARB and minor changes](governance-system--adoption-and-minor.png)

### Word intake: full route (planned)

![Word intake, full route](approval-sequence.png)

### Word intake: minor change (planned)

![Word intake, minor change](minor-change-sequence.png)

### Governance consumers

![Governance consumers](governance-system--governance-consumers.png)

### Azure DevOps and identity

![Azure DevOps and identity](governance-system--platform-and-identity.png)

## Regenerate

Terrane views, with Terrane 1.4.0, from its `50_ENGINE` folder:

```powershell
python -m terrane draw <repo>\docs\diagrams\system\governance-system.yaml --png --date 2026-12-08
```

Sequences, with the mermaid-cli pinned in docs-studio-publish (11.16.0), from
this folder. These two commands draw the full route; run the same two with
`minor-change-sequence` for the minor route.

```powershell
<docs-studio-publish>\node_modules\.bin\mmdc -i approval-sequence.mmd -o approval-sequence.svg -c mermaid-config.json
```

```powershell
<docs-studio-publish>\node_modules\.bin\mmdc -i approval-sequence.mmd -o approval-sequence.png -c mermaid-config.json -s 2 -b white
```

## Key

- Amber ellipse: person or role. Indigo box: system. Green barrel: file,
  list or register. Orange slanted box: platform setting or identity.
- Dashed border: planned.
- "Requests" on a line from a flow to the intake pipeline: the flow leaves a
  row in the Approvals list, and the pipeline takes it at its next run, up to
  15 minutes later. No flow starts the pipeline.
- "(branch)" in a label: built on a branch that is not merged.
- Angle brackets, such as `<APPROVER_GROUP>`: a value the organization
  supplies.

## Terrane limits

1. A flow can't show people acting partway through, so both intake
   sequences are in Mermaid.
2. Views over 30 boxes or 8 groups draw lines without labels
   (`draw/mode.py`). The intake is split across two views to stay under it.
3. Grouped views place labels away from their lines, so no view is grouped.
4. A line's status isn't drawn, so "(branch)" goes in the label.
5. A second interface between the same two systems is dropped from the
   drawing (`query.py`, `_append`), so one line carries every use: the
   intake pipeline's line to the repository says "draft PR, then sign-offs".
6. Cycles reorder the layout. The intake's flows and pipelines both read and
   write the Approvals list and the Status column, so those are drawn as
   registers, not systems, which keeps the loops out. The planned intake is
   left out of the system context for the same reason.
7. A person can link only to a system, not to a file, a setting or another
   person.
8. Icons: people have none. Systems share three glyphs. There are no marks
   for SharePoint, Teams, Power Automate, Outlook, Purview, AuditBoard or
   Backstage; Backstage's mark ships but isn't mapped.
9. The title block shows box and line counts, and it and the footer are in
   a monospace font. A sketch can't change either.
10. There are no Draft, Adopted or Deferred statuses.
11. Names wrap only at spaces, so `docs-studio-governance-approval` appears
    as "Approvals check".
12. A view is turned top to bottom when that fits the page 1.3 times better
    (`draw/elk.py`), and a sketch can't stop it. To keep the adoption view
    left to right, it leaves out docs-studio-publish: the sign-off an EA dev
    records for ARB is ARB's line to the repository.

Mermaid stops lifelines at 2,000 pixels unless the participants are repeated
at the bottom, so the sequences repeat them. A database participant's label
crosses its cylinder.

## Not drawn

- The registered control `CTL-ARCH-SIGNOFF` (board sign-off before a record
  is in force) and its policy `POL-ARCH-GOV`.
- terrane-governance (retired), and `charts: mermaid: terrane` in
  `governance.yaml`, which docs-studio-publish reads but nothing uses.
- Terrane's library patterns citing reference patterns (`method_ref:
  PAT-013`). Nothing checks the ids.
- In the intake design:
  - most of the statuses in section 6.6;
  - separation of duties: nobody approves their own submission, and the
    stand-ins step in, checked by the flows and again by the approval stage;
  - one unmerged submission per record (Waiting), and held branches rebased
    onto `main` (Conflict);
  - the two fingerprints and the four kinds of sign-off, which are only in the
    sign-offs register's description;
  - a submission covering several records, which is a note in the full route
    and a line in the Submissions list's description;
  - an EA dev's own change, which is only their line to the intake commands;
  - the intake's credentials: a `Sites.Selected` write grant on the intake
    site, a read grant for the approval stage, and `GOVERNANCE-INTAKE-TOKEN`
    on GitHub.

## From the sources

- The pipeline's Publish stage uploads only the SharePoint document bundle
  and the publication register. Backstage entities, the OSCAL and AuditBoard
  exports and the HTML site are pipeline artifacts for those systems to
  import. SharePoint site pages are published from the CLI.
- Terrane importing policies and controls from the index is on Terrane's
  `governance/register-reconciled` branch. process-studio reading the
  registers is on its `governance-register-complete` branch. Neither is
  merged.
- Under the intake design, the Azure DevOps Approvals check keeps only
  changes that alter published output without touching a record's approved
  text: branding, templates, pipelines, settings. Everything else is
  approved in SharePoint and Teams.
- Organization settings (`{{org.*}}`, `{{system.*}}`) are set once in
  `governance.yaml` and fill in every record. They are outside the approval
  fingerprints, so filling in the organization's name voids no approval; a
  settings change goes to the Approvals check.
- Existing records keep the approvals they have. A one-time
  `signoff baseline` writes `register/baseline.v1.json`; an unchanged record
  in it needs no sign-offs, and its first change takes the full route. It is
  drawn as a register in the change and approval view.
- A change to a shared block, such as a `cross.governance.*` chunk, is one
  submission covering every record that places it. The approvers decide once
  and the pipeline writes each record's sign-off.

## Sources (read 2026-12-08)

- architecture-governance-method at `5c8af8c`; its operating guide on
  `docs/operating-guide` at `6889052`.
- docs-studio-publish `feature/location-neutral-config` at `ce4cc7a`.
- The Word intake design: `docs/superpowers/specs/2026-12-08-word-intake-design.md`
  in docs-studio-publish, `feature/word-intake` at `58f8aa4`, after its
  builder review. Sections 6.1, 6.2, 6.4, 6.6, 6.7, 6.8 and 6.9. What starts
  the intake pipeline is from revision 3, 2026-12-23.
- Terrane 1.4.0; Terrane `governance/register-reconciled` at `10242b8d`.
- process-studio `governance-register-complete` at `1ac3db3`.
