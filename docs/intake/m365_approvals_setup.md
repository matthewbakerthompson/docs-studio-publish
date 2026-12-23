# Approvals in SharePoint and Teams: setup guide

How to set up governance approvals in Microsoft 365 with what exists today:
SharePoint lists, Power Automate flows built by hand, and both repositories in
Azure Repos. It needs no new code and no Power Automate Premium licence.

It is a first version of the
[Word intake design](../superpowers/specs/2026-12-08-word-intake-design.md).
Writers, editors and the SVP work the way that design describes: in Word,
SharePoint and Teams. The design's pipeline is not built yet, so an EA dev does
its part by hand (section 6).

> **Not yet run in a tenant.** The commands in this guide were run on a copy of
> the governance repository in December 2026. The SharePoint and Power Automate
> steps were checked against Microsoft's documentation, not in a live tenant.
> Run the test script in section 7 before real submissions go through.

**Contents**

1. [What you are setting up](#1-what-you-are-setting-up)
2. [Before you start](#2-before-you-start)
3. [Put both repositories in Azure Repos](#3-put-both-repositories-in-azure-repos)
4. [Create the SharePoint site](#4-create-the-sharepoint-site)
5. [Build the flows](#5-build-the-flows)
6. [What the EA dev does by hand](#6-what-the-ea-dev-does-by-hand)
7. [Test it](#7-test-it)
8. [Known limits, and what changes later](#8-known-limits-and-what-changes-later)

## 1. What you are setting up

```text
Writer      submits a Word file on SharePoint, then marks it ready for review
Editors     mark up the same file and answer in Teams      (a send-back returns it to the writer)
EA dev      copies the edits into the record and uploads a clean copy
SVP         reads the clean copy and answers in Teams      (approve, send back or reject)
EA dev      records both approvals and opens a pull request
Approver    approves the run in Azure DevOps               (someone other than the EA dev)
Pipeline    publishes to SharePoint after the merge
ARB         decides at its own meeting; an EA dev records that too
```

| Part | Where | Done by |
|---|---|---|
| Submitting, marking up, approving | SharePoint, Word, Teams | People, through six flows |
| Turning Word edits into the record | The governance repository | An EA dev, by hand |
| Recording who approved what | `register/signoffs/` in that repository | An EA dev, with `signoff record` |
| Checking that sign-offs cover the exact text | The build and the pipeline | Automatic |
| Checking that a sign-off matches SharePoint | Nowhere yet | A reviewer, by opening the link |

The editors and the SVP never open Azure DevOps. One person there still
approves each change, because today's pipeline asks for it on every governed
change.

## 2. Before you start

### 2.1 Names to agree on

This guide uses placeholders. Decide these first, and keep the list where the
people running this can find it.

| Placeholder | What it is |
|---|---|
| `<PROJECT>` | The Azure DevOps project that holds both repositories |
| `<RELEASE>` | The release tag of the toolchain, for example `v1.0.0` |
| `<INTAKE_SITE_URL>` | The SharePoint site for submissions |
| `<FLOW_ACCOUNT>` | The account that owns the flows. Not a person's own account |
| `<EDITOR_1>`, `<EDITOR_2>` | The two editors |
| `<EDITOR_STAND_IN>` | Approves in place of an editor who wrote the submission |
| `<SVP>`, `<SVP_STAND_IN>` | The adoption reviewer, and who acts when the SVP wrote it |
| `<EA_DEVS>` | The EA devs' addresses |
| `<EA_CHANNEL>` | The Teams channel for EA notices |

Use sign-in addresses for people. Nobody may approve their own submission, so
the stand-ins are required.

### 2.2 Licences and policies

**Who:** Power Platform administrator

- **`<FLOW_ACCOUNT>` needs a Microsoft 365 licence** that includes Power
  Automate, a mailbox and Teams. Add it to the team that holds `<EA_CHANNEL>`.
- **Every connector here is standard:** SharePoint, Approvals, Microsoft Teams
  and Office 365 Outlook. Do not add the
  [Azure DevOps connector](https://learn.microsoft.com/en-us/connectors/visualstudioteamservices/)
  to these flows. Microsoft lists it as Premium.
- **Data policies.** The four connectors have to be in the same group of the
  environment's data policy, or the flows are suspended.
- **Approvals needs a Dataverse database.** The default environment gets one by
  itself. In any other environment, the first approval flow has to be run by
  someone with an administrator role there
  ([Microsoft's prerequisites](https://learn.microsoft.com/en-us/power-automate/get-started-approvals)).

Keep the number of flow co-owners small. Anyone who can edit a flow can change
who is asked to approve.

## 3. Put both repositories in Azure Repos

**Who:** Azure DevOps project administrator, with a build engineer

Skip this section if both are already there and the toolchain has a tag.

| Repository | Holds | Changes |
|---|---|---|
| `docs-studio-publish` | The toolchain: code and pipeline template | When you take a new release |
| `architecture-governance-method` | The governance content and the pipeline files | With every governance change |

Put both in **one project**. Azure DevOps can stop a pipeline reaching a
repository in another project.

### 3.1 Bring them in

**If Azure DevOps can reach GitHub:** open **Repos > Files**, open the
repository menu at the top, and choose **Import repository**. Paste the clone
URL and keep the repository's name. A private source also asks for
credentials. Do this once for each repository.

**If it cannot**, create an empty repository with the same name, without a
README, and push to it from a PC that has the clone. Do this for each one:

```powershell
git remote add azure https://dev.azure.com/<organization>/<PROJECT>/_git/<repository>
```

```powershell
git push azure main
```

If your governance copy already has your organization's edits, commit them to
`main` before you push. Do this before you turn on the branch policy.

**Check:** each repository's default branch is `main`, and `governance.yaml` is
at the top of `architecture-governance-method`.

### 3.2 Tag a release of the toolchain

The pipeline runs one fixed release of the toolchain, not whatever is newest.
From a clone of `docs-studio-publish` in Azure Repos:

```powershell
git tag -a <RELEASE> -m "First release for our organization"
```

```powershell
git push origin <RELEASE>
```

If your remote is called `azure`, use that name instead of `origin`.

Then protect it. In **Project settings > Repositories >
`docs-studio-publish` > Security**, allow **Create tag** only for the people who
make releases, and leave **Force push** denied, because that permission also
deletes tags. Never move a tag. Make a new one.

### 3.3 Point the governance repository at it

In `architecture-governance-method`, replace `<PROJECT>` and `<RELEASE>` in
these two files, and delete `pipelines/azure-pipelines.github.yml`:

- `pipelines/azure-pipelines.yml`
- `pipelines/credential-expiry-check.yml`

`platform.yaml` already says `azure_repos`, so it needs no change.

### 3.4 Set up the pipeline

Work through the [setup checklist](../setup_checklist.md), phases 1 to 5. It
covers the Entra application, the publishing site, the environments, the branch
policy and the pipeline.

Two of its steps give no warning if you skip them: the required review of the
pipeline files (4.6) and the Required template check (4.8).

The first run may stop and ask for permission to use the
`docs-studio-publish` repository. A project administrator allows it once.

**Check:** a pull request that changes one word of a standard runs
**Validate**, then waits at **GovernanceApproval**.

## 4. Create the SharePoint site

**Who:** SharePoint site owner

Use a team site of its own, not the site the pipeline publishes to. When you
add a column, type its name exactly as shown, with no spaces. You can rename it
afterwards; the flows keep using the first name.

### 4.1 The Submissions list

Create a list called `Submissions`.

| Column | Type | Settings |
|---|---|---|
| `Title` | Already there | A short name for the submission |
| `RecordType` | Choice | Standard, Pattern. Required |
| `Kind` | Choice | New, Change, Minor change. Required |
| `RecordId` | Single line of text | For example `SEC-03`. Needed for a change |
| `WhatAndWhy` | Multiple lines of text, plain | Required. Also the place to ask for a new owner, severity or related standard |
| `ReadyForReview` | Yes/No | Default No. The writer sets it to Yes to send the file for review |
| `Status` | Choice | With writer, Making copy, In editorial review, EA check, With SVP, Ready to record, Awaiting ARB, Published, Adopted, Rejected, Withdrawn. Default With writer |
| `Round` | Number | Default 0 |
| `WorkingFile` | Hyperlink | Set by a flow |

In **List settings > Advanced settings**:

- keep **attachments** enabled;
- set **Create and Edit access** to *Create items and edit items that were
  created by the user*, and leave **Read access** at *Read all items*.

Under **Versioning settings**, keep a version each time an item is edited.

`Status` is for people to read. A writer can change it on their own row, and
that approves nothing. The approvals are in the next list.

### 4.2 The SubmissionApprovals list

Create a list called `SubmissionApprovals`. Each row is one answered approval
request, and it is the record that a sign-off links to.

| Column | Type | Settings |
|---|---|---|
| `Title` | Already there | |
| `SubmissionId` | Single line of text | Text, so that it can be used in a folder path |
| `RecordId` | Single line of text | |
| `Kind` | Choice | editorial, minor, ea_check, adoption_review |
| `Decision` | Choice | approved, sent_back, rejected |
| `Round` | Number | |
| `DecidedBy` | Single line of text | |
| `DecidedOn` | Date and time | Include the time |
| `FileChanged` | Yes/No | Default No |
| `ApprovedCopy` | Hyperlink | |
| `Comments` | Multiple lines of text, plain | |

Turn on versioning here too.

### 4.3 The two libraries

| Library | Holds | Who can edit |
|---|---|---|
| `SubmissionFiles` | One folder per submission, with the working file `submission.docx` | Everyone who submits or edits |
| `ReviewCopies` | One folder per submission: the copy sent out, each approved round, the clean copy | EA devs and `<FLOW_ACCOUNT>` only |

Keep versioning on in both. Do not turn on *Require check out*, because it
stops several people working in the same file.

### 4.4 Permissions

Stop inheriting permissions on `SubmissionApprovals` and `ReviewCopies` before
you set them.

| Who | Submissions | SubmissionApprovals | SubmissionFiles | ReviewCopies |
|---|---|---|---|---|
| Writers | Contribute | Read | Contribute | Read |
| Editors | Contribute | Read | Contribute | Read |
| SVP and stand-in | Contribute | Read | Contribute | Read |
| EA devs | Design | Read | Contribute | Contribute |
| `<FLOW_ACCOUNT>` | Design | Contribute | Contribute | Contribute |

The editors' stand-in gets the editors' permissions. The SVP has Contribute only
to be able to submit something too. EA devs and the flow account
need Design on `Submissions` because the setting in 4.1 would otherwise stop
them changing other people's rows.

Site owners can edit everything, including `SubmissionApprovals`. Keep them
few. The list's version history shows any row that was changed.

**Check:** signed in as a writer, you can edit your own row, cannot edit someone
else's, and cannot add a row to `SubmissionApprovals`.

### 4.5 The page

Make a page with:

- a **Submit** button that opens the `Submissions` new-item form;
- the blank Word files from section 6.1;
- the `Submissions` list, filtered to *Created by is \[Me\]*;
- a note for writers. Suggested text:

> **To submit something new:** fill in the form and attach one Word file. When
> the *Working file* link appears on your row, open it, check it, then set
> *Ready for review* to Yes.
>
> **To change a standard or pattern:** choose Change and give its id. EA will
> put a Word copy in your folder with Track Changes on. Edit that copy, then set
> *Ready for review* to Yes.
>
> **If it comes back:** the comments are in your email and in the file. Edit the
> same file and set *Ready for review* to Yes again.

## 5. Build the flows

**Who:** whoever owns Power Automate, signed in as `<FLOW_ACCOUNT>`

| # | Flow | Starts when |
|---|---|---|
| 1 | Submission received | A row is added to `Submissions` |
| 2 | Editorial review | A writer marks a new record or a change ready |
| 3 | Minor change review | A writer marks a minor change ready |
| 4 | EA check | Both editors approved |
| 5 | SVP review | The EA check passed |
| 6 | Reminders | Every morning |

### 5.1 Rules for every flow

- **Create each one as an automated cloud flow**, or a scheduled one for flow 6.
  Automated flows run as their owner, so writers and approvers need nothing
  extra.
- **Put the steps in a Scope named `Main`**, except the *Initialize variable*
  steps, which go before it. After it, add **Post message in a chat or channel**
  to `<EA_CHANNEL>`: "Submission *ID* stopped in *this flow*". In that step's
  **Run after** settings, choose *has failed* and *has timed out*, and clear
  *is successful*. Without this, a flow that fails tells nobody but its owner.
- **Flows stop after 30 days**, and a waiting approval stops with them
  ([Microsoft's limits](https://learn.microsoft.com/en-us/power-automate/limits-and-config)).
  On each approval step, set **Settings > Action timeout** to `P25D`, so that
  the message above is sent before that happens.
- **To restart a stopped run,** fix the cause, then open the run in the flow's
  run history and choose **Resubmit**. Flow 2 and flow 3 are different: set the
  row's `Status` to With writer and `ReadyForReview` to Yes instead.
- **Turn reassignment off** on every approval step. Otherwise an approver can
  hand the decision to someone else.
- **Leave the trigger's concurrency control off.** If you limit it to one run,
  a single waiting approval holds up every other submission.
- **Update item asks for the required columns again.** Fill each with the same
  column from the *Get item* step or the trigger.

Where a step shows an expression, open the expression box and type it there.
Step names inside expressions use underscores for spaces, so name your steps as
shown.

### 5.2 Flow 1: Submission received

**Trigger:** SharePoint, *When an item is created*, on `Submissions`.

1. **Create new folder** in `SubmissionFiles`. Folder path: the trigger's `ID`.
2. **Create new folder** in `ReviewCopies`. Folder path: `ID`.
3. **Condition:** `Kind Value` is equal to `New`.

If yes:

4. **Get attachments** for the item. Name it `Get attachments`.
5. **Condition**, as an expression that is equal to `true`:

   ```text
   and(equals(length(body('Get_attachments')), 1), endsWith(toLower(first(body('Get_attachments'))?['DisplayName']), '.docx'))
   ```

   - If yes:
     1. **Get attachment content.** File identifier:
        `first(body('Get_attachments'))?['Id']`
     2. **Create file** in `/SubmissionFiles/` followed by the `ID`. File name:
        `submission.docx`. File content: from the step before.
     3. **Update item** on `Submissions`: `Status` With writer, and
        `WorkingFile` set to
        `<INTAKE_SITE_URL>/SubmissionFiles/` + `ID` + `/submission.docx?web=1`.
   - If no: **Update item** with `Status` Withdrawn, then **Send an email (V2)**
     to `Created By Email`: "Please submit again with one .docx file attached."

If no (a change or a minor change):

6. **Update item**: `Status` Making copy, and `WorkingFile` as above.
7. **Post message in a chat or channel** to `<EA_CHANNEL>`: "Submission *ID*
   needs a Word copy of *RecordId*." An EA dev follows section 6.2.

### 5.3 Flow 2: Editorial review

**Trigger:** SharePoint, *When an item or a file is modified*, on `Submissions`.
In the trigger's **Settings > Trigger conditions**, add two lines:

```text
@equals(triggerOutputs()?['body/ReadyForReview'], true)
```

```text
@not(equals(triggerOutputs()?['body/Kind/Value'], 'Minor change'))
```

Before the scope:

1. **Initialize variable**, five times, each a String: `Editor1`, `Editor2`,
   `StandIn`, `Writer` and `FilePath`. Give the first three the addresses from
   2.1. `Writer` is the trigger's `Created By Email`. `FilePath` is
   `/SubmissionFiles/` + `ID` + `/submission.docx`.

In `Main`:

2. **Get item** from `Submissions`, by `ID`.
3. **Condition:** `ReadyForReview` is equal to `true` **and** `Status Value` is
   equal to `With writer`. If no, **Update item** with `ReadyForReview` No, then
   **Terminate** with status *Cancelled*. This stops a second request when a row
   is saved twice.
4. **Update item**, named `Start the round`: `ReadyForReview` No, `Status` In
   editorial review, and `Round`:

   ```text
   add(coalesce(outputs('Get_item')?['body/Round'], 0), 1)
   ```

   Later steps take the round number from this step's own `Round` output.

5. **Get file metadata using path**: `FilePath`. Name it `File at start`.
6. **Start and wait for an approval.** Name it `Ask the editors`.

   | Field | Value |
   |---|---|
   | Approval type | Approve/Reject - Everyone must approve |
   | Title | Review: *Title* (submission *ID*) |
   | Assigned to | The expression below |
   | Details | The text below |
   | Item link | The working file's address |
   | Requestor | `Writer` |
   | Enable notifications | Yes |
   | Enable reassignment | No |

   Assigned to, which puts in the stand-in when an editor wrote the submission:

   ```text
   concat(if(equals(toLower(variables('Writer')), toLower(variables('Editor1'))), variables('StandIn'), variables('Editor1')), ';', if(equals(toLower(variables('Writer')), toLower(variables('Editor2'))), variables('StandIn'), variables('Editor2')))
   ```

   Details:

   > **What and why:** *WhatAndWhy*
   >
   > Open the Word file, and add your comments and tracked changes there.
   >
   > **Approve** if the text is right as it reads with every remaining tracked
   > change accepted. **Reject** sends it back to the writer, and ends the round
   > for both editors. Reject if you changed the wording, so that the other
   > editor sees it.

7. **Get file metadata using path** again. Name it `File at end`.
8. **Condition:** `Outcome` is equal to `Approve`.

If yes:

9. **Get file content using path**: `FilePath`.
10. **Create file** in `/ReviewCopies/` followed by the `ID`. This keeps the
    exact file the editors approved where writers cannot change it. File name,
    where `formatNumber` stops `1` turning into `1.0`:

    ```text
    concat('round-', formatNumber(outputs('Start_the_round')?['body/Round'], '0'), '.docx')
    ```

11. **Select** (Data Operation), name it `Names`. From: the approval's
    `Responses`. Switch the map to text mode and enter
    `item()?['responder']?['displayName']`.
12. **Create item** in `SubmissionApprovals`:

    | Column | Value |
    |---|---|
    | `Title` | *ID* editorial round *n* |
    | `SubmissionId`, `RecordId`, `Round` | From the submission |
    | `Kind` | editorial |
    | `Decision` | approved |
    | `DecidedBy` | `join(body('Names'), '; ')` |
    | `DecidedOn` | The approval's `Completion date` |
    | `FileChanged` | `not(equals(outputs('File_at_start')?['body/ETag'], outputs('File_at_end')?['body/ETag']))` |
    | `ApprovedCopy` | `<INTAKE_SITE_URL>/ReviewCopies/` + `ID` + `/` + the file name from step 10 + `?web=1` |
    | `Comments` | The approval's `Response summary` |

If no:

13. The same **Select** and **Create item**, with `Decision` sent_back and no
    approved copy. Give this second Select its own name, and use that name in
    `DecidedBy`.
14. **Update item**: `Status` With writer.
15. **Send an email (V2)** to `Writer` with the `Response summary` and the link
    to the file.

### 5.4 Flow 3: Minor change review

Open flow 2, choose **Save as**, and change four things:

1. The second trigger condition becomes
   `@equals(triggerOutputs()?['body/Kind/Value'], 'Minor change')`.
2. The approval type becomes **Approve/Reject - First to respond**. One editor
   is enough.
3. Both rows it writes to `SubmissionApprovals` have `Kind` minor.
4. After the approved row, add **Update item** with `Status` Ready to record, and
   a message to `<EA_CHANNEL>`: "Minor change *ID* to *RecordId* is approved.
   Record it (guide section 6.5)."

Turn the new flow on. Power Automate leaves a copied flow off.

### 5.5 Flow 4: EA check

**Trigger:** SharePoint, *When an item is created*, on `SubmissionApprovals`.
Trigger conditions:

```text
@equals(triggerOutputs()?['body/Kind/Value'], 'editorial')
```

```text
@equals(triggerOutputs()?['body/Decision/Value'], 'approved')
```

1. **Get item** from `Submissions`, by the trigger's `SubmissionId`.
2. **Update item**: `Status` EA check.
3. **Start and wait for an approval**: *Approve/Reject - First to respond*,
   assigned to `<EA_DEVS>` separated by semicolons, reassignment off. Item link:
   the trigger's `ApprovedCopy`. Details:

   > Follow section 6.3 of the setup guide. Approve only after this round's
   > clean copy, `clean-copy-`*Round*`.docx`, is in the submission's folder in
   > ReviewCopies.
   >
   > File changed during the round: *FileChanged*

4. **Condition:** `Outcome` is equal to `Approve`.
   - If yes: **Create item** in `SubmissionApprovals` with `Kind` ea_check,
     `Decision` approved, `Round` from the trigger, and `ApprovedCopy` set to the
     clean copy's address. Fill the other columns as in flow 2.
   - If no: the same with `Decision` sent_back, then **Update item** with
     `Status` With writer, and an email to the submission's `Created By Email`.

### 5.6 Flow 5: SVP review

**Trigger:** the same as flow 4, with `ea_check` in place of `editorial` in the
first condition.

Before the scope, **Initialize variable** three times: `SVP` and `SVPStandIn`
with their addresses, and `CleanCopy` as:

```text
concat('/ReviewCopies/', triggerOutputs()?['body/SubmissionId'], '/clean-copy-', formatNumber(triggerOutputs()?['body/Round'], '0'), '.docx')
```

The round number in the name means the SVP can never be sent an earlier round's
copy.

1. **Get item** from `Submissions`, by `SubmissionId`. Name it `Submission`.
2. **Get file metadata using path**: `CleanCopy`. Name it `Copy at start`. If the
   clean copy is missing, the flow stops here and the channel is told.
3. **Update item**: `Status` With SVP.
4. **Start and wait for an approval.** Name it `Ask the SVP`. Type: **Custom
   Responses - Wait for one response**, with the options `Approve`, `Send back`
   and `Reject`. Reassignment off. Item link: the clean copy. Assigned to:

   ```text
   if(equals(toLower(outputs('Submission')?['body/Author/Email']), toLower(variables('SVP'))), variables('SVPStandIn'), variables('SVP'))
   ```

   Details: *WhatAndWhy*, and for a change a link to `comparison-`*Round*`.docx`
   in the same folder.
5. **Get file metadata using path**: `CleanCopy`. Name it `Copy at end`.
6. **Create item** in `SubmissionApprovals` with `Kind` adoption_review, and
   `Decision`:

   ```text
   if(equals(outputs('Ask_the_SVP')?['body/outcome'], 'Approve'), 'approved', if(equals(outputs('Ask_the_SVP')?['body/outcome'], 'Reject'), 'rejected', 'sent_back'))
   ```

   Fill the other columns as in flow 2. `FileChanged` compares `Copy at start`
   with `Copy at end`.
7. **Switch** on the approval's `Outcome`:

   | Case | Steps |
   |---|---|
   | `Approve` | **Update item**: `Status` Ready to record. Message to `<EA_CHANNEL>`: "Submission *ID* (*RecordId*) is approved. Record it (guide section 6.4)." |
   | `Send back` | **Update item**: `Status` With writer. Email the writer the comments |
   | `Reject` | **Update item**: `Status` Rejected. Email the writer the comments |

### 5.7 Flow 6: Reminders

**Trigger:** *Recurrence*, once a day.

1. **Get items** from `Submissions`, with this filter query. It finds
   submissions that have not moved for seven days:

   ```text
   (Status eq 'In editorial review' or Status eq 'EA check' or Status eq 'With SVP' or Status eq 'Ready to record') and Modified lt '@{addDays(utcNow(), -7)}'
   ```

2. **Condition:** `length(outputs('Get_items')?['body/value'])` is greater
   than 0.
3. If yes: **Create HTML table** with `ID`, `Title` and `Status Value`, then a
   message to `<EA_CHANNEL>` that contains it.

An approval that has timed out cannot be answered. Restart it as 5.1 describes.

## 6. What the EA dev does by hand

Commands run from the governance repository, with the toolchain installed as the
governance repository's `docs/OPERATING_GUIDE.md` section 2 describes. The
examples use submission 7, a change to `SEC-03`.

**Once, before the first submission,** switch on the approval rules. In
`governance.yaml`, use the mapping form:

```yaml
approval:
  require:
    Proposed: [editorial, adoption_review]
    Adopted: [editorial, adoption_review, board]
    Deprecated: [editorial, adoption_review, board]
```

Do this as part of the ordered list in section 6 of the operating guide, not on
its own. Records your organization already approved have to be covered by
`signoff baseline`, which runs once and comes near the end of that list. Until
then, the build asks for these sign-offs on every existing record.

### 6.1 Make the blank Word files

Do this once. The pattern template converts as it is:

```powershell
pandoc templates\pattern_document_template.v1.md -f gfm -t docx --reference-doc=branding\reference.docx -o "New pattern.docx"
```

The standard template is full of fill-in codes that mean nothing in Word. Save
this as `new-standard.md` outside the repository instead, and convert it with
the same command:

```markdown
# New standard: title, stated as a requirement

## 1. Standard Statements

- R01 (must): One requirement per line. Use must, should or may.
- R02 (should): The next requirement.

## 2. Purpose

### 2.1 Understanding This Standard

Why this standard exists, and when a team meets it.

### 2.2 Practical Examples

**Compliant Example:** What following it looks like.

**Non-Compliant Example:** What not following it looks like.

## 3. Applicability

Which systems, data or teams it applies to.

### 3.1 Exceptions and Considerations

When an exception is reasonable, and what a request must include.

## 4. Verification & Evidence

How a reviewer can tell it is being followed, and what evidence shows it.
```

### 6.2 Make a Word copy for a change

1. Get the record's full text. Patterns are in the build already. For
   standards, add `"standards"` to `include_source_documents` in
   `config/publish.config.json` **on your PC only, and do not commit it**.
   Then build. This takes about a minute:

   ```powershell
   python C:\repos\docs-studio-publish\scripts\build_single_source_doc_system.py --governance-root .
   ```

2. Turn that one record into Word:

   ```powershell
   pandoc (Get-Item artifacts\doc_system\documents\SEC-03_*.md).FullName -f gfm -t docx --reference-doc=branding\reference.docx -o sent.docx
   ```

3. Undo the settings change. This drops every uncommitted edit in that file:

   ```powershell
   git checkout -- config/publish.config.json
   ```

4. Open `sent.docx` in Word, turn on **Review > Track Changes > For Everyone**,
   and save.
5. Upload it twice: to `ReviewCopies/7` as `sent.docx`, and to
   `SubmissionFiles/7` as `submission.docx`.
6. Set the row's `Status` to With writer, and tell the writer.

A pattern's diagrams appear in this copy as their source text. Tell the writer
to leave that alone and to describe any change to a diagram in a comment.

### 6.3 The EA check

The editors have approved, and Teams asks you to check. If the request says the
file changed during the round, open the file's version history first. Comments
alone cause this too, and they do not matter. If the wording changed after the
first editor answered, reject the check so that both editors see the final text.

The steps below are for round 1. Use the round's own number in the file names.

1. Download `sent.docx` and `round-1.docx` from `ReviewCopies/7`, and convert
   both the same way:

   ```powershell
   pandoc sent.docx -f docx -t gfm --wrap=none --track-changes=accept -o sent.md
   ```

   ```powershell
   pandoc round-1.docx -f docx -t gfm --wrap=none --track-changes=accept -o approved.md
   ```

2. List what changed. Because both files went through the same conversion, this
   shows only the edits people made:

   ```powershell
   git diff --no-index --word-diff sent.md approved.md
   ```

3. On a branch named `intake/7`, make those edits in the record. **Never paste
   the converted file over the record.** The conversion loses the record's
   fields, its shared text blocks and its diagrams. Leave out edits to text the
   toolchain writes (operating guide, section 3.3). For a new record, follow
   section 3.4 of that guide, and put the id you give it in the row's `RecordId`.
4. **Set the new version now**, for example `v2.0`, and the owner if it
   changes. Both are part of what the SVP approves, and changing them later
   cancels the approvals. `status`, `effective_date` and `next_review_date` are
   not, and can wait.
5. Refresh the derived text and the index:

   ```powershell
   python -m docs_studio_publish.cli derive --governance-root .
   ```

   ```powershell
   python -m docs_studio_publish.cli index --governance-root .
   ```

6. Build, and make `clean-copy-1.docx` from the record with the steps in 6.2.
   For a pattern, build with `--with-pandoc --strict-exports` and use the Word
   file it writes, so that the SVP sees diagrams and not their source.
7. Check that the clean copy says what the editors approved. Convert it to
   `clean.md` as in step 1, then compare. Only the version and derived text
   should differ. For a pattern, compare a copy made as in 6.2, because the
   diagrams in the SVP's copy are pictures:

   ```powershell
   git diff --no-index --word-diff approved.md clean.md
   ```

8. For a change, make `comparison-1.docx` with Word's **Review > Compare**, from
   `sent.docx` to `clean-copy-1.docx`.
9. Upload both to `ReviewCopies/7`. Commit and push the branch. Do not open a
   pull request yet.
10. Approve the check in Teams.

If you cannot apply an edit as written, reject the check and say why. From here
on, do not change the record's text. One changed word cancels the approvals.

### 6.4 Record the approvals and publish

The SVP has approved. Open the submission's two approved rows in
`SubmissionApprovals`: the last `editorial` one and the `adoption_review` one.
If `FileChanged` is Yes on the SVP's row, the clean copy changed while they were
reading it. Do not record it. Send it round again.

1. Record both decisions, with the names and dates from the rows. The evidence
   is the link to each row:

   ```powershell
   python -m docs_studio_publish.cli signoff record SEC-03 --governance-root . --kind editorial --decision approved --board EDITORS-2027-01-05 --by "First Editor,Second Editor" --decided 2027-01-05 --reference SUB-7 --evidence "<link to the editorial row>"
   ```

   ```powershell
   python -m docs_studio_publish.cli signoff record SEC-03 --governance-root . --kind adoption_review --decision approved --board SVP-2027-01-07 --by "Reviewer Name" --decided 2027-01-07 --reference SUB-7 --evidence "<link to the adoption_review row>"
   ```

   `--by` splits names at commas, so write "First Last" and not "Last, First".
   Use the same `--reference` for both. `DecidedOn` may show a different day from
   yours, because Power Automate records times in UTC.

2. Check it. Both kinds should be listed, each marked `[this text]`:

   ```powershell
   python -m docs_studio_publish.cli signoff list SEC-03 --governance-root .
   ```

3. What happens next depends on the record:

   | The record is | Do this |
   |---|---|
   | New, Draft or Proposed | Set `status: Proposed`, run `index` again, commit, and open the pull request. Set the row to Awaiting ARB once it has merged |
   | Already in force | Set the row to Awaiting ARB and keep the branch. The build refuses the change until ARB has decided |

4. In the pull request, a second EA dev opens both evidence links and checks the
   names, dates and decisions against the sign-off files. Nothing else checks
   this today.
5. Someone other than you approves the run in Azure DevOps. Merge it, and the
   pipeline publishes.

**When ARB approves,** record it on the held branch, or on a new branch if the
record was merged as Proposed. Set `effective_date` and `next_review_date`
first:

```powershell
python -m docs_studio_publish.cli signoff record SEC-03 --governance-root . --decision approved --board ARB-2027-01-14 --by "Chair Name,Member Name" --decided 2027-01-14 --reference SUB-7 --evidence "<link to the minutes>" --adopt
```

`--adopt` refuses if the text is not what the SVP approved under that
reference. Open the pull request, and set the row to Adopted when it has merged.
The operating guide's section 4.2 lists everything else a record in force needs,
such as your organization's name in `governance.yaml`. If anything on that list is
missing, `--adopt` says what, and records nothing. Fix it and run the same
command again. If the fix changes the owner or the text, it needs new approvals
first.

### 6.5 Record a minor change

One editor has approved. Make the edits as in 6.3, steps 1 to 5, with the next
minor version, for example `v2.1`. Then:

```powershell
python -m docs_studio_publish.cli signoff record SEC-03 --governance-root . --kind minor --amends <approval_sha256> --decision approved --board EDITORS-2027-02-03 --by "First Editor" --decided 2027-02-03 --reference SUB-9 --evidence "<link to the minor row>"
```

`approval_sha256` is in the file under `register/signoffs/` for the approval
being amended.

If the command answers "this change takes the full route", the edit changed what
the record requires. Set the row's `Kind` to Change and its `Status` to With
writer, and ask the writer to send it again. A record that is covered only by the
baseline also takes the full route for its first change.

Set the row to Published when the pull request has merged.

## 7. Test it

Use a test copy of the site, or real people who know it is a test. Use a Draft
standard, and close the pull request without merging.

| # | Do this | Expect |
|---|---|---|
| 1 | Submit a new standard with one `.docx` | The file is in `SubmissionFiles`, and the row has a working link |
| 2 | Submit one with no file | The row is Withdrawn, and an email asks for one file |
| 3 | Mark it ready for review | Both editors are asked in Teams. The row says In editorial review |
| 4 | One editor rejects | The other editor's request closes. The writer gets the comments |
| 5 | Send it again, and both approve | `round-2.docx` is in `ReviewCopies`, with one approved editorial row |
| 6 | Edit the file between the two answers | `FileChanged` is Yes on the row |
| 7 | Submit something as an editor | The stand-in is asked, not that editor |
| 8 | Submit something as the SVP | The SVP's stand-in is asked |
| 9 | Approve the EA check with no clean copy | The channel gets a "stopped" message, and the SVP is not asked. Upload the copy and resubmit the run, and the SVP is asked |
| 10 | The SVP sends back, then approves on a second pass | Two `adoption_review` rows. The row says Ready to record |
| 11 | Record both approvals (6.4) | `signoff list` shows both kinds on `[this text]` |
| 12 | Change one word of the record afterwards | `signoff list` says it changed since it was approved |
| 13 | Submit a minor change, and both editors get it | The first answer decides |
| 14 | As a writer, try to add a row to `SubmissionApprovals` | SharePoint refuses |

## 8. Known limits, and what changes later

**Limits of this version:**

- **Nothing compares a sign-off with SharePoint automatically.** An EA dev types
  the names and dates, and a second person checks them in the pull request.
- **An EA dev retypes the edits.** The comparison in 6.3 step 7 is what shows
  that the record says what was approved.
- **Someone still approves in Azure DevOps** on every governed change.
- **Every writer can open every working file.** The approved copies are
  protected, and version history shows who edited what.
- **Two submissions can be open on the same record.** Check the list before you
  make a Word copy, and finish one first.
- **Flow run history is kept for 30 days.** Keep the two lists and
  `ReviewCopies` for as long as your records policy says approvals must be kept.

**What the [planned work](../superpowers/plans/2026-12-09-word-intake-roadmap.md)
replaces:**

| Today | Later |
|---|---|
| Making Word copies and comparing by hand (6.2, 6.3) | Plan 2 converts Word files both ways |
| Branches, clean copies and `signoff record` by hand (6.3 to 6.5) | Plan 3 adds a pipeline that does this |
| A second person checking the evidence links | Plan 4 checks each sign-off against the approvals list |
| The Azure DevOps approval on every governed change | Plan 4 asks only when no recorded approval covers the change |

The design has its flows start the pipeline through the Azure DevOps connector,
which it lists as standard. Microsoft now lists it as Premium, so plan 3 has to
settle that first: either the pipeline checks the list on a schedule, or one
licensed account starts it.

The lists, the libraries and the people's part of the flows are meant to carry
over, with changes. The design records one row per person in the approvals
list, for example, where this version records one per request.

## Where the detail lives

| Topic | Document |
|---|---|
| Entra, environments, branch policy, checks | [`setup_checklist.md`](../setup_checklist.md) |
| How the Azure DevOps approval works | [`teams_approval_workflow.md`](../teams_approval_workflow.md) |
| Approval rules, kinds of sign-off, the baseline | [`operations_guide.md`](../operations_guide.md), section 3.7 |
| The full design, and why it is built this way | [Word intake design](../superpowers/specs/2026-12-08-word-intake-design.md) |
| Writing records, and the order for a first adoption | `docs/OPERATING_GUIDE.md` in the governance repository |
