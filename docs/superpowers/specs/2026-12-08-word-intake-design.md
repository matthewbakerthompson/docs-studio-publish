# Word intake and review for standards and patterns: design

Status: approved 2026-12-09, at revision 2 (review and approval move into
SharePoint and Teams). Revision 3, 2026-12-23: the intake pipeline looks for
work on a schedule, instead of being started by the flows.
Repositories: `docs-studio-publish` (the toolchain, where the code goes) and
`architecture-governance-method` (the governance content, which gains a
pipeline file, settings and two Word templates).

## 1. Intent

People across the organization know what a standard or pattern should say,
but most will never use git, and two of the three people who approve
governance are not technical. The organization wants governance written,
reviewed and approved the way those people already work: in Word, on
SharePoint, with approvals in Teams. It wants the result to land in the
governance repository as an ordinary change that carries a record of who
approved exactly what.

So until approval, the Word file is the working copy:

1. A writer submits a Word file on SharePoint.
2. Two editors mark up that same file, round after round, until both approve.
3. An EA dev checks the converted result.
4. The department's SVP approves it for adoption.
5. It lands in the governance repository as Proposed.
6. ARB approves it at its own meeting, an EA dev records that, and the record
   is in force.

Small corrections after approval take a shorter route that the system checks.

SharePoint, Teams and Power Automate are the front door and the approval
desk. Everything that writes to the governance repository is the pinned
toolchain, run by Azure DevOps pipelines. The repository stops asking people
to approve in Azure DevOps. Instead it checks that the approvals recorded in
SharePoint cover exactly the text being merged.

## 2. What the user decided

From revision 1 (earlier on 2026-12-08), still standing:

- A submission is a **standard or a pattern**, as a Word file: a **new**
  record or a **change** to an existing one.
- The front door is a **SharePoint page**.
- **Approach A**: an Azure DevOps intake pipeline fetches the file from
  SharePoint, converts and checks it, writes to the repository, and writes
  the status back. Power Automate handles people: approvals and notices.
  Revision 3 changes what starts the pipeline.
- **Page option 1**: a SharePoint list, one row per submission, submitted
  through the list's own new-item form, opened from a button on the page. The
  list is also the tracker. A Power Apps form can replace the list form later
  without changing anything behind it.
- Accepted proposals:
  - Writers start from our Word templates.
  - Exported Word files carry the record's id and the version they were made
    from.
  - The converter takes back only authored sections.
  - Requirement ids are kept, never renumbered.
  - The converter proposes the next free id for a new record.
  - The writer is told at each step.

Revision 2:

- **Two of the three approvers are not technical.** Approval moves upstream
  into SharePoint, Power Automate and Teams. Nobody approves in Azure DevOps
  or reads markdown in order to approve.
- **Two layers of approval**: editorial, by two editors who must both
  approve; then adoption review, by the department's SVP.
- **Editors mark up the same Word file** the writer submitted, so all
  commentary is kept in one place. There are as many rounds as needed, and
  the writer revises the same file each time.
- **ARB meets separately.** Its approval is logged separately, and an EA dev
  updates the record's status in the repository by hand.
- **Minor changes after approval** (links and the like) take a minor-change
  route that the system checks (approach A of three, section 3.4), approved
  by **one editor**.
- The user confirmed these calls on 2026-12-08:
  - Conversion runs on every submission.
  - The EA dev's check comes before the SVP's review.
  - The SVP can approve, reject or send back. A send-back goes to the writer,
    then through both editors again.
  - A change to an in-force record is not merged until ARB approves. A new
    record lands as Proposed straight away.
  - A minor change raises the version (v1.0 to v1.1) and the record stays in
    force. If the system finds that what the record requires has changed,
    the submission moves to the full route.
  - EA devs' own changes to Proposed or in-force records go through the same
    approvers. Drafts stay free to edit.
  - Derived cross-references are not part of what an approval covers.
  - Nobody approves their own submission, and this is enforced where the
    approval is requested.
  - A change starts from a Word copy of the current version with Track
    Changes on. Standards are therefore not published as Word files.
- **Existing governance is not reopened** (2026-12-09). The current library
  already has approvals under the organization's existing process. Each
  existing record is exempt until its first change, and that change takes
  the full route (6.7, "Existing records").
- **Organization settings are managed in one place** (2026-12-09). Values
  such as the organization's name are set once in `governance.yaml` and
  fill in every record, as they do today. Approvals do not cover them, so
  changing them breaks no approval.

Revision 3 (2026-12-23):

- **The intake pipeline runs on a schedule**, every 15 minutes, and looks in
  SharePoint for work. The flows were going to start it through the Azure
  DevOps connector, which needs a Power Automate Premium licence. The other
  choice was one service account with that licence (3.5).

## 3. Approaches

### 3.1 How a submission reaches the repository

- **A. The pipeline fetches it (chosen).** An Azure DevOps pipeline finds
  the submission on its schedule, reads the file through Microsoft Graph,
  converts it with the toolchain, and writes to the repository. Only the pinned toolchain writes governance, and nothing in it
  depends on the repository's host.
- **B. The flow pushes the Word file into the repository.** This needs no
  extra SharePoint permission. But a flow edited in the portal would write to
  the governance repository, Word files would land in branch history, and it
  is tied to Azure Repos.
- Dropped outright:
  - converting inside Power Automate, which loses document structure and
    cannot apply the record rules;
  - an Azure Function, which would be a second place where the pandoc and
    toolchain versions drift from the pipeline's.

### 3.2 What the submission page is

- **1. The list's own form (chosen to start).**
- **2. Microsoft Forms plus the list.** Uploads land in the form owner's
  OneDrive, a resubmission arrives as a new response, and people look in two
  places.
- **3. A Power Apps form over the list.** This is friendlier, and it can
  replace option 1 later without changing anything behind it.

### 3.3 Where review and approval happen (revision 2)

- **In SharePoint and Teams, on the Word file (chosen).** Editors mark up
  the file itself, approvals arrive in Teams, and the repository verifies
  them.
- **In an Azure DevOps pull request after conversion (revision 1).** This
  would have put the non-technical approvers in Azure DevOps, reviewing
  markdown, and the markup would have lived in pull-request comments rather
  than in the document.

### 3.4 Minor changes after approval (revision 2)

- **A. A minor-change route checked by the system (chosen).** Each approval
  is tied to two fingerprints: one of the whole text, and one of just what
  the record requires. A change that leaves "what it requires" unchanged
  needs one editor's approval, and the record stays in force.
- **B. Approvals cover only what the record requires.** Links and examples
  could then change with no approval at all. But nobody would approve those
  edits, and a changed link can change the meaning.
- **C. Every change takes the full route.** Nothing to build, but a typo
  would need both editors, the SVP and ARB.

### 3.5 What starts the pipeline (revision 3)

- **A. A schedule (chosen).** A flow leaves a request in the Approvals list,
  and the pipeline looks for requests every 15 minutes. This needs no
  Premium licence, and nothing in Power Automate can start a pipeline. A
  step can wait up to 15 minutes, and runs that find nothing still use agent
  time (section 5).
- **B. One licensed service account.** An automated flow, owned by an
  account with a Premium licence, starts the pipeline through the Azure
  DevOps connector. Steps start at once. There is a licence to pay for, and
  an account with rights in both systems to look after.
- Dropped outright: the connector inside the item actions. A flow a person
  runs from a row uses that person's licence, so every writer would need
  Premium.

## 4. Goals, non-goals, anti-goals

Goals:

- A writer with a Word file and a SharePoint login can propose a new
  standard or pattern, a change, or a minor correction, without git or
  Azure DevOps.
- Editors and the SVP review and approve only in Word and Teams.
- Every comment and tracked change from every round is kept, and becomes the
  evidence behind the approval.
- What lands in the repository is exactly the text that was approved, and
  the repository can prove it.
- The writer and the approvers can see where a submission is at any time.
- A link fix in an in-force standard needs one editor's approval, not four
  people's.

Non-goals:

- Principles, policies, procedures, controls and the registers are not
  submitted through Word. Only standards and patterns.
- Recording ARB's decision automatically. It stays a manual step for an EA
  dev.
- Merging automatically. An EA dev merges.
- Turning a free-form document into a finished record. Free-form files are
  accepted, converted as far as possible and marked for shaping.
- Submitters outside the organization (guests).
- Replacing git for EA devs.

Anti-goals (a failure even if it works):

- Anything outside the pinned toolchain writing to the governance
  repository.
- A record reaching the repository as Proposed or Adopted with text that no
  approver saw.
- Anything deciding an approval from the Status column, from a row anyone
  can edit, or from a flow's say-so without a trusted record (5.7).
- A person approving their own submission.
- A minor-change approval covering a change to what a record requires.
- The converter inventing an organization-owned value: owner, organization
  name, approvers, dates of a decision.
- Renumbering requirement ids.
- Losing review commentary.

## 5. Constraints

- **Hosting is deferred.** The governance repository may be on Azure Repos or
  GitHub (`platform.yaml`, `repository.host`). Azure DevOps runs the
  pipelines either way. The flows talk only to SharePoint, Teams and
  Outlook, so they do not change with the host. The
  toolchain's pull-request code must handle both hosts, as
  `docs_studio_publish/platform.py` already does when resolving pull
  requests.
- **The toolchain is pinned.** The governance repository runs a tagged
  release (`pipelines/`), and `pipelines/` is governed. The intake pipeline
  follows the same pattern.
- **SharePoint permissions are staged.** The toolchain authenticates with an
  Entra application and Microsoft Graph `Sites.Selected` per-site grants
  (`docs/setup_checklist.md`, 1.3 and 1.4). SharePoint's own REST API needs a
  certificate for app-only access (1.6), so the design uses Graph only: list
  items and drive files, never list-item attachments, which Graph does not
  expose.
- **Licensing.** The flows use only standard connectors: SharePoint
  (including the "For a selected item" trigger), Approvals, Microsoft Teams
  and Office 365 Outlook. They avoid the
  [Azure DevOps connector](https://learn.microsoft.com/en-us/connectors/visualstudioteamservices/),
  which Microsoft lists as Premium, and the "When an HTTP request is
  received" trigger, which needs a premium licence. Confirm these connectors'
  licensing in the tenant before building.
- **Scheduled runs and agent time.** Azure Pipelines allows
  [about 1,000 scheduled runs of a pipeline a week](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/scheduled-triggers);
  one every 15 minutes, day and night, is 672. Every run uses agent time,
  even when it finds nothing to do. Microsoft's
  [free tier of hosted agents](https://learn.microsoft.com/en-us/azure/devops/pipelines/licensing/concurrent-jobs)
  is 1,800 minutes a month, and the governance pipeline draws on it too.
  Running day and night is about 2,900 runs a month, which would use it up
  even at a minute each. Twelve hours each weekday is about 1,050. A paid
  hosted job has no monthly limit.
- **Power Automate's time limits.** A flow run stops after 30 days, and an
  approval waiting longer than that times out. Rounds can run long, so no
  flow waits across a round. Each step is a short flow started by an event,
  and a daily flow re-issues approvals before they expire.
- **SharePoint version history can be trimmed** by library version limits
  and automatic version trimming. Evidence therefore never depends on
  version history alone (5.4).
- **Windows agents and PowerShell**, as the existing template uses.
- **Prerequisite:** the platform profile and GitHub support from
  docs-studio-publish PR #5 must reach `main` (PR #6 does this), because
  intake reads the host from the platform profile.
- **Organization-owned values stay placeholders**: the site URL, list and
  library names, the editors, the SVP, the stand-ins, the EA dev group, the
  flows' service account, the Teams channel and the approver group. None is
  invented.

## 6. The design

### 6.1 People

| Role | Who | Does |
|---|---|---|
| Writer | Anyone in the organization with access to the intake site | Submits; revises the same file; sends it for each round |
| Editors | Two named people, `<EDITOR_1>` and `<EDITOR_2>` | Mark up the file; approve or send back each round; either one approves a minor change |
| SVP | `<SVP>`, the department's SVP | Adoption review: approves, rejects or sends back the clean copy |
| EA devs | `<EA_DEV_GROUP>` | Check the converted result before the SVP; merge; record ARB's decision; start reviews of their own changes |
| ARB | The Architecture Review Board | Approves adoption at its own meetings, logged in its own governance log |
| Stand-ins | `<EDITOR_STAND_IN>`, `<SVP_STAND_IN>` | Approve in place of an editor or the SVP who wrote the submission |

**Separation of duties.** Nobody approves a submission they wrote:

- If the writer is an editor, the other editor and the editors' stand-in
  approve.
- If the writer is the SVP, the SVP's stand-in approves.

The flows apply this when they request an approval. The pipeline checks it
again when it verifies the approvals (6.7).

### 6.2 The routes

**Full route** (new records and changes):

```text
Writer: new row + Word file (from a template), or "Start a change"
        (the pipeline puts a copy of the current version in the folder, Track Changes on)
  │  Send for review
  ▼
Check (pipeline): convert, run the record checks, report on the row, add comments to the review log
  │  errors → With writer (the report says what to fix)
  │  sketches or replaced pictures → With EA for drawing → EA dev draws them in Mermaid → check again
  ▼
Editorial round n: each editor gets a Teams approval for the file
  │  either sends back → With writer → writer revises the same file → Send for review → round n+1
  ▼  both approve
Prepare (pipeline): convert the approved version, set the next major version,
        build the clean copy (and, for a change, a comparison), commit to intake/<id>, open a draft pull request
  ▼
EA check: an EA dev reviews the draft pull request and the report
  │  send back → With writer → back through the editors (one editor if what
  │              the record requires is unchanged, both otherwise)
  ▼  pass
SVP: a Teams approval for the clean copy
  │  send back → With writer → editorial round;   reject → Rejected
  ▼  approve
Land (pipeline): write the editors' and the SVP's sign-offs into the branch
  ├─ new record, or a change to a Draft or Proposed one: status Proposed; pull request ready
  │     → checks → EA dev merges → published as Proposed; the row stays open as Awaiting ARB
  └─ change to an in-force record: pull request held, still a draft, status Awaiting ARB
  ▼
ARB approves at its meeting → an EA dev records it with `signoff record --board ARB --reference <submission> ... --adopt`
  (on the held branch for a change; on branch intake/<id>-arb for a Proposed record) → Adopted → published
```

Each pipeline step starts at the next scheduled run after it is asked for,
up to 15 minutes later in the pipeline's running hours (6.8).

ARB's sign-off names the submission it approves. `--adopt` refuses unless
the record's present text is that submission's approved text, directly or
through valid minor sign-offs. If a later full-route change to the record
landed while ARB was deciding, the EA dev takes the later one to ARB
instead.

**Minor route:**

```text
Writer: "Start a change" marked Minor (copy of the current version, Track Changes on) → Send for review
Check (pipeline): convert; compare what the record requires with the current record
  ├─ changed   → moved to the full route; the writer is told which part changed
  └─ unchanged → one Teams approval sent to both editors; the first answer counts
Land (pipeline): convert the approved version, set the next minor version (v1.0 → v1.1),
        write a minor sign-off that amends the approved text; the record keeps its status
        → pull request → checks → EA dev reviews and merges → published
```

**EA devs' own changes.** An EA dev changes the text of a Proposed or
in-force record on a branch, directly or through a chunk it places. This
covers any record type, principles included. Validate refuses the change
until approvals cover it, and its message names the command to run. That
command, `intake request`, creates the submission row, records the branch
as its origin, and puts a comparison and a clean copy in the folder. The
same check picks the route. The full route starts at the editorial round.

**One submission can cover several records.** A change to a shared block,
such as a `cross.governance.*` chunk that 153 records place, is one
submission, not one per record. The approvers decide once, and the pipeline
writes each record's sign-off from that one decision. The usual check picks
the route:

- minor, when no record's requirements change (the footer, notices and
  record-keeping blocks);
- full, when the block sits in a requirements section.

For these submissions the branch is the working copy, not a Word file.
Editors mark up the generated copy. The EA dev makes the changes on the
branch and runs `intake request` again for the next round. When the
approvals are in, `intake collect` writes the sign-offs into the branch.
Drafts need none of this.

**One unmerged submission per record.** A submission blocks others on its
record until its change is merged. A second submission is held as Waiting,
with the first one's number on the row. A new record that has merged as
Proposed no longer blocks, even though its row stays open until ARB decides.
A change to an in-force record blocks until ARB decides, because it is held
unmerged. An EA dev can withdraw the open submission if the new one is more
urgent.

### 6.3 The Submissions list

One row per submission. The row id is the submission number. It appears in
the branch name (`intake/<id>`), the pull request, the sign-offs and every
notice.

| Column | Set by | Notes |
|---|---|---|
| Title | Writer | A short name for the submission |
| Record type | Writer | Standard or Pattern |
| Kind | Writer, then check | New, Change or Minor change. The check can move Minor change to Change |
| Record id | Writer (Change, Minor change), pipeline (New: the proposed id) | |
| What and why | Writer | Required. Becomes the pull request description and the summary in every approval |
| Attachment | Writer | New only: one `.docx`, copied into the library on creation |
| Status | Flows and pipeline only | See 6.6. For people to read; nothing decides on it (6.7) |
| Round | Flows | The editorial round number |
| Working file | Flow | Link to the Word file in the library |
| Clean copy, Comparison, Review log | Pipeline | Links in the submission folder |
| Report | Pipeline | The converter's and checks' report, plain text |
| Review link | Pipeline | The pull request |
| Origin | Flow or `intake request` | Writer, or the EA dev's branch |
| Waiting for | Flow | The open submission on the same record |
| Created by | SharePoint | The writer, used as the commit author |

The page carries the "Submit" button, the two blank templates, a "Start a
change" button (the same form with Kind preset), and a "My submissions"
view.

People act through **item actions**: flows on the "For a selected item"
trigger, run from the row's menu. The writer has Send for review and
Withdraw. EA devs have Pass EA check, Send back and Close. Each action
checks the person's role before it does anything. Nobody edits Status.

### 6.4 The working file

- **One file per submission**, in `Submission files/<id>/`. The writer and
  the editors co-author it in Word, in the desktop app or the browser. The
  flow that creates the folder gives the writer, the editors (or their
  stand-ins) and the EA devs edit access, and the SVP read access.
- **New records** start from a submission template (standard or pattern).
  - Each template carries the template guidance and the section headings the
    converter expects.
  - It also has a **Record details** table at the top, holding the fields a
    writer may set:
    - Standard: title, domain, severity, key control, owner, the principles
      it derives from, related standards, framework reference ids, evidence
      types, required metadata fields.
    - Pattern: title, primary domain, TOGAF domain, owner, and the pattern
      metadata the record carries in its body.
  - The pattern template is built from `pattern_document_template.v1.md`,
    which matches the real pattern records. `pattern_template.v1.md` is not
    used.
  - Fields the process owns are not in the table, and are ignored if typed
    anywhere: status, version, approval fields, effective and review dates,
    the governance blocks.
- **Changes and minor changes** start from a copy that the pipeline exports
  from the current record. It carries the same Record details table and the
  stamp, with **Track Changes switched on** in the file's settings. Every
  edit shows as a tracked change, so the editors see exactly what is
  proposed.
- **Markup.** Comments and tracked changes build up over the rounds. The
  writer resolves comments and accepts or rejects suggestions as they
  revise.
- **What an approval means.** Approving the file means approving it as it
  reads with every remaining tracked change accepted, and the Teams approval
  says so. The pipeline accepts those changes when it converts the exact
  version that was approved. Nobody cleans up the file after approval, so
  nobody edits it between approval and conversion.
- **Comments never change the text and are never converted. They are
  kept**:
  - At every check and at the end of every round, the pipeline adds to the
    submission's **review log**. For each comment and reply it records the
    author, the time, the text it is anchored to and whether it is resolved.
    It also summarizes the tracked changes in that version.
  - It saves a copy of every version an editor approved into
    `Submission files/<id>/approved/`.
  - When the submission lands, the review log is committed with the
    sign-offs (6.7).
- **The stamp.** Every exported copy carries three custom document
  properties:
  - the record id;
  - the governance commit it was built from;
  - a digest of the record's authored content at that commit.

  Word keeps custom properties when a file is edited and saved. Blank
  templates carry a stamp that says "new".
- **Diagrams are pictures, with their source attached.** Each diagram in an
  exported copy is a picture. Its Mermaid source travels hidden with the
  picture, in its alt text or a custom XML part (the builder's choice).
  Editors and the SVP see pictures, never code.
  - A picture left alone keeps its source.
  - A deleted picture removes the diagram.
  - A new picture (a sketch, a screenshot), or an existing one the writer
    has replaced, needs drawing. After the check, before the editorial
    round, the submission goes to an EA dev (status With EA for drawing).
    The EA dev draws it in Mermaid, and the pipeline puts the rendered
    diagram, with its source, into the Word file in place of the sketch.
    The editors therefore review and approve the real diagram.
  - A writer who wants a diagram changed replaces it with a sketch, or
    describes the change in a comment on it.

  Pattern section 7 check blocks stay visible as code, because that is how
  they are published.
- **What else a round trip loses.** `{{chunk}}` placements export as their
  resolved text. The converter therefore never takes governance blocks back
  from Word (6.5).

### 6.5 The converter

`python -m docs_studio_publish.cli intake convert --file <docx> --governance-root <repo> [--type standard|pattern] [--submission <id>] --report <path>`

The converter runs pandoc (`-f docx --track-changes=accept`; comments are
dropped from the record because they live in the review log). It maps the
result onto a record and writes the record file into the working tree, plus
a report (JSON and plain text). It refuses `.doc`, `.docm`,
password-protected and oversized files, with a reason.

1. **Which record.** From the stamp. Without a stamp, a heading such as
   `SEC-03 — ...` that names an existing record makes it a change with no
   known base, which is reported for EA. Otherwise the record is new.
2. **Sections.** It reads the sections by their headings in the template:
   - Standard: statements (1), purpose text (2.1, authored prose only),
     practical examples (2.2), applicability (3), exceptions (3.1),
     verification and evidence (4).
   - Pattern: every hand-written section (the records have 10 to 12), the
     "Satisfies standards" and "Derived from principles" lists as ids (the
     labels are derived), and the pattern metadata.

   It ignores everything `derive` writes and every governance block. If the
   writer edited those, the report lists each edit as ignored.
3. **Record details** become frontmatter fields, checked against the
   vocabularies the toolchain already holds (domains, principle ids,
   standard ids, reference ids). Unknown values are kept as written and
   reported.
4. **Requirement ids.** Statements are read as `R<nn> (<obligation>):
   <text>`:
   - A statement that keeps its label keeps its id.
   - A statement with no label gets the next unused number for that record,
     never a number used before.
   - A statement missing from the submission is removed.
   - A malformed label or a missing obligation is reported.
5. **Diagrams and checks.**
   - A picture carrying Mermaid source becomes that Mermaid block.
   - A picture without source is saved to `Submission files/<id>/intake/`
     and as a pipeline artifact. It is never committed, and it makes the
     check send the submission for drawing (6.4).
   - A diagram whose picture was deleted is removed.
   - Pattern section 7 check blocks are read back as code and validated
     against `patterns/checks/`.
6. **New records.** The id is the next free one in the domain, reported as a
   proposal. Status is Draft until Land sets it. The owner is what the
   writer wrote, else the placeholder `EA`; never invented.
7. **Conflicts.** The converter rebuilds the full record from the record at
   the stamped commit, with the submitted authored content applied. It then
   three-way merges that with the current record: base is the stamped
   commit, ours is the current record, theirs is the submission. Because
   there is one open submission per record, the current record differs from
   the stamped one only when a change made outside intake merged meanwhile.
   - Edits that do not overlap apply.
   - Overlapping edits leave the record unchanged and set the status to
     Conflict, which an EA dev resolves.
8. **Other records are never changed.** A new pattern that lists a standard
   rewrites that standard's derived pattern list. Derived text is outside
   every approval (6.7), so this needs no new approval of the standard.
9. **Submitted text is data.** Template tokens typed by a writer
   (`{{chunk:...}}`, `{{include:...}}`, `{{...}}`) are escaped so they render
   as text. HTML is stripped to text.
10. **Free-form files** (no template headings) become a new Draft record
    with the whole text under purpose, marked "needs shaping" for EA.

The converter is pure: given the same file and the same governance commit,
it writes the same record and report. It needs no network.

### 6.6 Statuses

| Status | Set by | Means | Who is told |
|---|---|---|---|
| Making copy | Flow, on a new Change or Minor change row | Waiting for the next pipeline run, or being exported from the current version | No one |
| With writer | Flow or pipeline | The file is with the writer: new, sent back by an editor, the EA dev or the SVP, or failing the check. The notice says why | Writer |
| Checking | Flow | Waiting for the next pipeline run, or being converted and checked | No one |
| With EA for drawing | Pipeline | The file has a sketch or a replaced picture for an EA dev to draw in Mermaid before the editors see it | EA channel, writer |
| In editorial review | Flow | Round n is out with both editors | Editors (Teams approval), writer |
| With an editor | Flow | A minor change is out with the editors; the first answer counts | Editors, writer |
| Preparing | Flow | Waiting for the next pipeline run, or converting the approved version and building the clean copy | No one |
| EA check | Pipeline | The draft pull request is open for an EA dev | EA channel (Teams card) |
| With SVP | Flow | The adoption review is out | SVP (Teams approval), writer |
| Landing | Flow | Waiting for the next pipeline run, or writing the sign-offs | No one |
| Ready to merge | Pipeline | The pull request is ready for an EA dev | EA channel |
| Awaiting ARB | Pipeline, or Publish stage on merge | The SVP approved. A new or Proposed record is merged and published as Proposed, or a change to an in-force record is held unmerged | Writer, EA channel |
| Published | Publish stage | A minor change, merged and published | Writer |
| Adopted | Publish stage, when the pull request recording ARB's decision merges (on `intake/<id>` or `intake/<id>-arb`) | In force | Writer |
| Conflict | Pipeline | The record changed elsewhere in the same places | Writer (an EA dev has it), EA channel |
| Waiting | Flow | Another submission on this record is open | Writer |
| Rejected | Flow (SVP) or EA dev | Closed without change | Writer |
| Withdrawn | Writer or EA dev | Closed by request | Writer, editors if an approval was out |
| Failed | Pipeline | A step failed, for example the file was unreadable | Writer, EA channel |

### 6.7 Approvals: what they bind to, where they live, how the repository checks them

**Two fingerprints** replace today's single approval digest
(`approval_digest` in `governance/signoffs.py`):

- **Full text.** The record's fields and resolved text, less what a decision
  moves (today's `LIFECYCLE` set). Also less the derived cross-references:
  everything `derive` writes, listed in `derive.py`. Each derived fact is
  approved in its home record. A pattern's "Satisfies standards" list is
  approved with the pattern. A standard's principles are approved in its own
  `derived_principles` field.

  Organization settings that the text places (`{{org.*}}`, `{{system.*}}`
  from `governance.yaml`) are left as names, as the date already is. They
  are settings, not record content, and they change through the settings
  path below. Without this, filling in the organization's name would void
  every approval at once. Shared governance blocks (`cross.governance.*`)
  stay in: a change to one is a single submission covering every record
  that places it (6.2).
- **Requirements.** Only the parts that set what a record requires. The
  parts are a setting in `governance.yaml` (`approval.requirements`), keyed
  by section heading rather than number, with these defaults:
  - Standard: the title; section 1 statements, with their ids and
    obligations; section 3 applicability; section 3.1 exceptions; section 4
    verification and evidence, with the required metadata fields; and the
    fields `severity`, `is_key_control`, `required_fields`,
    `evidence_types` and `verification_summary`.
  - Pattern: section 2 (when to use); section 3 traceability (the ids);
    section 4 architecture; section 5 steps; section 6 required
    configuration; section 7 verification and its checks; section 11
    compliance notes and exceptions.

  Everything else is outside it: purpose and understanding, examples,
  references, owner, team templates, operational and security
  considerations, the reference implementation.

A sign-off binds to the full-text fingerprint, as today's does, and also
stores the requirements fingerprint.

**Kinds of sign-off.** There is one file format, `governance-signoff/2`.
`board` names the body, as today, and a new `kind` field says which kind of
sign-off it is:

| Kind | Who | Written from |
|---|---|---|
| `editorial` | Both editors (or stand-in), `decided_by` naming each | The Approvals list |
| `adoption_review` | The SVP (or stand-in) | The Approvals list |
| `board` | ARB | `signoff record`, by an EA dev, as today |
| `minor` | One editor | The Approvals list |

How the kinds work together:

- A `minor` sign-off names the full-text fingerprint of the text it
  **amends**. It is valid only if its requirements fingerprint equals that
  text's. The approvals of the amended text then carry over to the new text.
  A chain of minor sign-offs can be any length, and each link must keep the
  requirements fingerprint.
- `signoff record --adopt` refuses to adopt unless the record's present text
  is the text of its latest `adoption_review` sign-off, directly or through
  a chain of valid minor sign-offs.
- `approval.require` in `governance.yaml` says which kinds each status needs
  on the present text, directly or carried over. The proposed defaults:
  - Proposed: `editorial` and `adoption_review`.
  - Adopted and Deprecated: those two plus `board`.

  The file has none of this today.

**Existing records keep the approvals they already have.** The current
library was approved under the organization's existing process, and that is
not reopened. When the organization switches these rules on, a one-time
command (`signoff baseline`) writes `register/baseline.v1.json`: for each
existing record that has no sign-offs, its id, its full-text fingerprint and
its governed status at that moment. A record that already has sign-offs is
left out; its approvals stand on their own. It is committed through a
reviewed pull request. It is generated in the organization's own copy of the
repository, not in the public one. Set `lifecycle: map:` before writing it,
since it records each status as it reads then.

- A record in the baseline keeps the approvals it had at the status its
  entry records. While its full-text fingerprint still matches the entry, it
  is covered for the kinds the current `approval.require` names for that
  status. An in-force status (Adopted, Deprecated) the rules do not name
  takes the kinds Adopted needs, as everywhere else. A Draft entry covers
  nothing, so a Draft raised to Adopted by hand still needs its sign-offs.
- A later decision on that same text that turns a kind down ends the cover
  for that kind: a rejection, a deferral, or an approval later revoked.
- Its first change, from a writer or an EA dev, takes the full route. There
  is no approved text in the repository for a minor sign-off to amend.
  After that change lands, the record is under the normal rules and drops
  out of the baseline.
- Derived cross-references and organization settings are outside the
  fingerprint. Rewording those, or filling in the organization's name, does
  not count as a change.
- The baseline is written once and never added to. A record created later
  is never exempt.

Approvals already recorded as `governance-signoff/1` keep standing too. Such
a file is matched against the digest it was taken on: today's
`approval_digest`, with nothing masked as derived and the organization
settings at their values. So it stands until the record's text changes, as
it does today. It reads as a `board` sign-off and never anchors a minor
sign-off. A `governance-signoff/2` file is matched only against the new
full-text fingerprint, and a format 1 file only against the old digest.

**Where approvals live: the Approvals list.** A second SharePoint list,
`<Submission approvals>`, is append-only. It has one row per decision, per
request to the pipeline, and per pipeline result:

- the submission and the record;
- the kind:
  - a decision: `editorial`, `ea_check`, `adoption_review` or `minor`;
  - a request: `requested`, with the step asked for;
  - a result: `checked`, `prepared`, `done` or `failed`, with the request it
    answers;
- the person and their decision, with comments;
- the time;
- the file version that was approved;
- the full and requirements fingerprints;
- the clean copy's hash and the commit.

Only the flows' service account and the pipeline's identity can write to it.
Everyone else can read it.

The Status column on the Submissions list is for people to read, and
nothing decides on it. The flows and the pipeline decide what to do next from
the Approvals list. For example, the SVP's approval is requested only when the list holds
both editors' approvals of the current text, a `prepared` result and a
passed `ea_check`.

**A request is not an approval.** It only names the step to run next.
`prepare` and `land` read the decisions themselves from the list, and refuse
when the approvals they need are not there.

**An approval stands for the text as it was when it was given.** The flow
records the file's version at the moment each editor answers. When Prepare
converts the approved versions, any editor whose version converts to
different text from the final one is asked again. Comment-only changes
leave the text alone, so they never void an approval.

**How the repository checks them.**

- `intake collect <submission>` turns Approvals list rows into sign-off files
  and commits the review log to `register/reviews/<id>.md`. The pipeline runs
  it at Land. EA devs run it on their own branches.
- It does not matter who writes the files. The governance pipeline's
  approval stage checks every sign-off that names a submission against the
  Approvals list, through Graph:
  - the record, kind, people, decision, date and fingerprint must match;
  - no approver may be the submission's writer;
  - each editor must be a configured editor or stand-in, and the SVP the
    configured SVP or stand-in.
- ARB's sign-offs are not in the Approvals list. They are checked as today:
  recorded by an EA dev, then reviewed in the pull request by a second EA
  dev against ARB's log.

**The Azure DevOps approval stage.** GovernanceApproval stops waiting for a
person when verified sign-offs cover every record whose approved text the
change touches. It records that verification as its approval evidence.

It still asks the approver group, as today, when the change alters published
output without touching any record's approved text: branding, templates,
pipelines, settings. The separation-of-duties check on that path is
unchanged.

Validate copes with a push that has no person behind it
(`Build.RequestedForEmail` empty, which today exits 1) when verified
sign-offs cover every change.

### 6.8 The intake pipeline

`azure-pipelines/governance-intake.yml` in the toolchain, extended by
`pipelines/azure-pipelines.intake.yml` in the governance repository. It has
no CI or pull-request trigger, and no flow starts it. It runs on a schedule,
every 15 minutes, and an EA dev can run it by hand when something cannot
wait. The logic is `intake run`, so it is tested Python, not pipeline script.

**How it finds work.** When a step is needed, a flow appends a `requested`
row to the Approvals list with the submission, the step and the file version
it is for. Each run takes the requests that no result answers yet, oldest
first. After each one it appends the row that answers it: `checked` for
`check` and `draw`, `prepared` for `prepare`, `done` for `copy`, `log` and
`land`, or `failed` with the reason.

- The request names the file version because the writer may have started
  revising by the time the pipeline reads it. `log` reads the version the
  round ended on, not the newest.
- One failed request does not stop the others. It sets the status to Failed
  and is not tried again by itself. An EA dev tries it again with a run by
  hand that names the request (`intake run --request <row>`).
- A run that dies before it answers a request leaves it open, and the next
  run takes it. Doing a step twice is harmless (section 7, decision 8).

**A run with nothing to do stops early.** The first stage only reads the
list. The second starts only when a request is open. It checks out the
governance repository and the pinned toolchain, and installs as Validate
does, without the Node and PDF tool chains except where noted.

**One run works at a time.** The second stage takes an
[exclusive lock](https://learn.microsoft.com/en-us/azure/devops/pipelines/process/approvals#exclusive-lock)
with `lockBehavior: runLatest`: a run that finds another one working waits,
and only the newest waiting run goes on. It reads the list again once it has
the lock. The schedule's `batch` setting cannot do this. It has no effect
when `always` is on, and `always` has to be on because most runs follow no
commit.

**The schedule is in the governance repository's file,** because Azure
Pipelines does not read schedules from a template. Its times are in UTC and
cannot come from a variable, so each organization sets its running hours in
that line. It ships as every 15 minutes in working hours on weekdays. A
request made outside those hours waits for the next working morning. An
organization with paid agent capacity can run it day and night (section 5).

| Step | Asked for when | Does |
|---|---|---|
| `copy` | A Change or Minor change row is created | Exports the current record to Word (stamp, Record details, Track Changes on) into the folder; status With writer |
| `check` | The writer sends for review | Reads the newest file version through Graph. Stops if its hash equals the last check's. Converts, then runs `derive`, `index` and the quality gate in a scratch working tree. For a minor change, compares the requirements fingerprint with the current record's. Writes the report, adds to the review log, and appends a `checked` row (pass or fail, fingerprints, version) |
| `draw` | An EA dev marks the drawings done | Renders the EA dev's Mermaid files from `Submission files/<id>/drawings/`, puts each into the Word file in place of its sketch with the source attached, then runs `check` again |
| `log` | A round ends | Adds that version's comments and tracked changes to the review log; saves approved versions to `approved/` |
| `prepare` | Both editors approved | Reads both approvals from the Approvals list, and refuses without them. Converts each approved version and requires the same text from each (else that editor is asked again). Sets the next major version. Commits to `intake/<id>` (from `main`, or onto the held branch). Builds the clean copy (Word and PDF, with the PDF tool chain) and, for a change, the comparison. Opens a draft pull request. Appends a `prepared` row. Status EA check |
| `land` | The SVP approved, or an editor approved a minor change | Reads that approval from the Approvals list, and refuses without it. Checks the branch head is the prepared commit (for a minor change, it prepares first, setting the next minor version). Runs `intake collect`. Sets Proposed for a new record. Marks the pull request ready, or leaves it a draft and sets Awaiting ARB for a change to an in-force record |

- Commits name the writer as author (from Created by) and the build identity
  as committer.
- A held branch is rebased onto `main` when `main` moves. If the rebase
  changes the record's full-text fingerprint, the submission goes to
  Conflict.

Credentials:

- The publishing Entra application, with a `Sites.Selected` `write` grant on
  the intake site, from the existing secrets variable group. It reads the
  library and writes both lists.
- The governance pipeline's approval stage needs a `read` grant on the
  intake site.
- Repository writes use the build identity on Azure Repos: Contribute,
  Create branch, and Contribute to pull requests, limited to `intake/*` by
  branch security. On GitHub they use a separate write token
  (`GOVERNANCE-INTAKE-TOKEN`, contents and pull requests write), because the
  existing `GOVERNANCE-REPOSITORY-TOKEN` is read-only by design.

### 6.9 The flows, by job

To ask for a pipeline step, a flow appends a `requested` row to the Approvals
list and sets the status that goes with the step (6.6, 6.8).

1. **Submission created.** For a new submission, copies the attachment to
   `Submission files/<id>/` and links it as the working file. For a change or
   minor change, asks for `copy`. For an EA dev's own change, where the
   folder is already filled, asks for `check`. In each case it sets the
   folder's permissions. If the record already has an open submission, it sets
   Waiting instead.
2. **Item actions** (For a selected item). Send for review asks for `check`.
   Withdraw closes the submission. Pass EA check appends an `ea_check` row.
   Drawings done asks for `draw`. Send back records the EA dev's comments and
   sets With writer. Close rejects the submission. Each action checks the
   person's role.
3. **Editorial round.** Starts on a passing `checked` row for a full-route
   submission.
   - Sends each editor, or the stand-in, a Teams approval with links to the
     file and the report. Each approval offers "Approve" and "Send back" and
     says that approving accepts every tracked change left in the file.
   - Records each answer, with the file version, in the Approvals list.
   - A send-back ends the round: it cancels the other approval, asks for
     `log`, and sets With writer.
   - When both editors approve, it asks for `log` and then `prepare`.
4. **SVP review.** Starts on an `ea_check` pass. Sends the SVP, or the
   stand-in, a Teams approval with the clean copy, the comparison and the
   review log. The choices are Approve, Send back and Reject. Approve
   asks for `land`; Send back sets With writer; Reject sets Rejected.
5. **Minor approval.** Starts on a passing `checked` row for a minor change.
   Sends one approval to both editors, and the first answer counts. An
   editor who wrote the submission is left out. An approval asks for `land`.
6. **Notices.** Start on a status change. They email the writer and post a
   card to the EA Teams channel for the statuses marked in 6.6. A card
   informs; it has no approve button.
7. **Daily housekeeping.** Re-issues approvals before Power Automate's
   30-day limit, and reminds approvers and writers of submissions that have
   waited longer than `<N>` days.

The flows are documented as specs in the toolchain (`docs/intake/`), with
exported solution packages kept beside them for reference. They are built in
the tenant by hand.

### 6.10 Changes to existing toolchain parts

| Part | Change |
|---|---|
| `governance/signoffs.py` | Two fingerprints; derived text and organization settings left out; `kind`, `amends`; carried-over standing; the `--adopt` check; `governance-signoff/2`; `signoff baseline` and the baseline exemption |
| `derive.py` | Marks the spans it writes, so the fingerprints can leave them out |
| `governance.yaml` (governance repository) | `approval.require` by status and kind; `approval.requirements` per record type |
| `governance-approval.yml` | GovernanceApproval verifies sign-offs against the Approvals list; Validate copes with an empty requester when sign-offs cover the change; a step at the end of Publish sets the row to Published or Adopted when the pull request's branch is `intake/<id>` |
| Build and export | One-record Word export on demand (the `copy` step), with Track Changes on and the stamp; the clean copy; the comparison; the two submission templates |

### 6.11 Settings

There is a new `intake` block in the governance repository's
`config/publish.config.json`. It holds:

- the intake site URL;
- the two list names and the library name;
- the maximum file size;
- the roles: the editors, the SVP, the stand-ins and the EA dev group, as
  `<placeholders>`;
- the reminder and re-issue periods.

The tenant and client come from the existing `publishing.sharepoint` block.
The roles are set here, under governance, and the approval stage verifies
against these values. The flows use the same values.

The intake pipeline's running hours are not here. They are in its own file
(6.8).

## 7. Decisions inside the design

1. **The working copy is where the change was written.** That is the Word
   file for a writer's submission, and the branch for an EA dev's change.
2. **The Approvals list is the record of approvals.** It is written only by
   the flows' service account and the pipeline. The Status column is for
   reading.
3. **Approvals are of text, not of a file.** Each binds to fingerprints of
   the converted text. The pipeline accepts tracked changes on the exact
   version approved, and the SVP approves a clean copy made from the
   converted text.
4. **The EA check comes before the SVP**, so a technical fix never voids the
   SVP's approval.
5. **One unmerged submission per record**, and one submission for a change
   that spans records.
6. **Derived cross-references are outside every approval**, because each
   fact is approved in its home record.
7. **Evidence is kept in two places.** The approved Word versions and images
   stay in SharePoint. The review log (text) is committed with the
   sign-offs, so the commentary survives SharePoint retention.
8. **The pipeline is idempotent.** It compares file hashes and fingerprints,
   and does nothing when there is nothing new. A step asked for twice is
   harmless.
9. **The system decides what counts as minor**, by comparing requirements
   fingerprints, not by anyone's judgement.
10. **Azure DevOps asks a person only for changes outside a record's
    approved text.**
11. **A change to an in-force record is held until ARB approves.** A new
    record lands as Proposed.
12. **Existing approvals stand.** Records approved under the existing
    process are exempt until their first change, against a fingerprint
    baseline written once.
13. **The pipeline looks for work; nothing calls it.** Requests wait in the
    Approvals list, so one made while the pipeline is down, or outside its
    hours, is not lost.

## 8. Testing

- **Round trip.** Export every standard and pattern to Word and convert each
  back unedited. The authored content and frontmatter must come back
  unchanged. This runs in the toolchain suite against the governance
  repository, as the parity tests do.
- **Edits.** Fixture Word files for each case in 6.5:
  - a changed statement, an added statement and a removed statement;
  - an edited derived section (ignored) and an edited governance block
    (ignored);
  - changed Record details;
  - a new image;
  - a conflicting edit and a non-overlapping concurrent edit;
  - no stamp; a free-form file; `.docm`; a password-protected file;
  - template tokens in the text;
  - tracked changes, which are accepted;
  - comments, which are dropped from the record and kept in the review log.
- **Fingerprints.**
  - A derived-only change leaves both fingerprints unchanged.
  - A change to any requirements part changes the requirements fingerprint.
  - A change to the owner, a link or an example changes only the full-text
    fingerprint.
- **Sign-offs.**
  - Minor chains carry approvals over.
  - A minor sign-off over a requirements change is invalid.
  - `--adopt` refuses text the SVP did not approve.
  - `approval.require` is enforced per status.
  - The baseline: an unchanged exempt record passes, and a changed one
    fails until approved. A derived-only change or an organization-setting
    change leaves it exempt. A record created after the baseline is never
    exempt.
- **Verification.** The approval stage runs against a fake Approvals list,
  and must refuse:
  - a tampered fingerprint;
  - an approver who is the writer;
  - an approver who is not a configured editor;
  - a missing editor;
  - a sign-off with no row behind it.
- **Pipeline steps.** Each step runs against a fake Graph and a fake
  repository host, for both hosts.
- **Finding work.** Against a fake Approvals list:
  - open requests are taken oldest first, and an answered one is not taken
    again;
  - a failed request does not stop the next one, and is taken again only
    when a run names it;
  - a request left open by a run that died is taken by the next run;
  - `log` reads the version its request names when the file has a newer one;
  - `prepare` and `land` refuse a request with no approvals behind it;
  - with no open request, nothing is checked out or installed.
- **Flows.** A written test script, run in a test site, for each route:
  - a new record;
  - a change with two editorial rounds and an SVP send-back;
  - a minor change that passes;
  - a minor change moved to the full route;
  - an EA dev's change;
  - an approval re-issued before expiry;
  - a writer who is an editor.
- **End to end, once, in a tenant.** One new standard and one change to a
  pattern through the real page, flows and pipelines, checked against the
  setup checklist.

## 9. Left to the builder

- Exact column internal names, flow trigger conditions and expressions, and
  how the flows read the roles from the governance repository.
- The Graph calls and the pull-request REST calls per host.
- The formats of the report and the review log, within "readable in a
  browser by a non-technical person".
- How the comparison is produced. It must be generated from the two texts,
  not from Word's Compare, and show insertions and deletions.
- How comments and tracked changes are read from the `.docx`.
- The three-way merge mechanics (for example `git merge-file`), within 6.5
  step 7.
- Where in the build the stamp is written, and the exact digest: it must
  change when authored content changes and not when only derived text does.
- How `derive` marks the spans it writes.
- Splitting the work into pull requests. A suggested order:
  1. fingerprints and sign-off kinds;
  2. the converter and export changes;
  3. the intake pipeline steps;
  4. the approval-stage verification;
  5. the flows.
- The identity the pull-request check uses to read the Approvals list. It
  should be its own, read-only.
- How many times a request is taken when its run keeps dying, before it is
  marked failed.
- How `intake request` asks for a check on the rounds after the first.
- Edge cases:
  - a held branch that picks up a shared-block change when it is rebased:
    no rebased text may land without an approval covering it, so it needs
    one editor's confirmation (the minor route), not a Conflict;
  - refusing new files on closed rows;
  - reserving proposed new ids across open submissions;
  - not failing the publish stage when a status write-back fails;
  - whether the governance pipeline runs on draft pull requests;
  - how long Approvals list rows are retained.
