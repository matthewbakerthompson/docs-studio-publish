<#
.SYNOPSIS
    Post a Teams notification telling the approver group that a run is waiting.

.DESCRIPTION
    Notification only. This flow used to carry the decision: it ran a Teams
    approval and then wrote a decision JSON file into the agent workspace, which
    the gate believed. That is retired. The decision is now an Azure DevOps
    Environment approval check, and the only thing this card does is tell people
    it is waiting and give them the link.

    Two consequences follow from that and both are deliberate:

      * No callback token is sent, because nothing calls back. The old token was
        sent *to* the flow and never verified on the way back, so it protected
        nothing while looking like it did.
      * A failure here is reported, not failed on, and reported as information
        rather than as a build warning. If the card does not arrive, the approval
        is still pending in Azure DevOps and still visible on the run; blocking
        the pipeline because a notification did not send would make a convenience
        into an outage.

        The reason it must not be a warning either is the same reason it must not
        use continueOnError: both mark the task SucceededWithIssues, which makes
        the run PartiallySucceeded, and the publishing build downloads this run's
        approval evidence with allowPartiallySucceededBuilds: false. Not having a
        Teams flow at all is a supported configuration -- teams_notification is
        declared not required in examples/approval_config.sample.json -- so
        warning about it turned every pull request orange and left the granted
        approval with no acceptable carrier to the merge build.

        The condition stays visible without setting the task result: it is
        printed in this step's log and attached to the run summary through
        task.uploadsummary. Locked by
        scripts/testing/approval/test_validate_stage_result.py.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$RequestFile,

    [string]$FlowUrl = "",

    [Parameter(Mandatory = $true)]
    [string]$ApprovalUrl,

    [string]$Environment = ""
)

$ErrorActionPreference = "Stop"

function Write-GovernanceNote {
    <#
        Say it in the log and in the run summary, and set no task result. The
        summary is what an operator looking at the run page sees; the log line is
        what they find when they open the step. Neither is a task.logissue, for
        the reason in the header comment.
    #>
    param([Parameter(Mandatory = $true)][string]$Message)

    Write-Host "GOVERNANCE NOTE: $Message"

    $temp = $env:AGENT_TEMPDIRECTORY
    if (-not $temp) { $temp = [System.IO.Path]::GetTempPath() }
    $summaryPath = Join-Path $temp "governance-notes-approval-notification.md"
    Set-Content -Path $summaryPath -Encoding UTF8 -Value @(
        "### Approver notification",
        "",
        "- $Message",
        "",
        "The approval itself is unaffected: it is pending in Azure DevOps and visible on this run."
    )
    Write-Host "##vso[task.uploadsummary]$summaryPath"
}

if (-not (Test-Path $RequestFile)) {
    throw "Approval request file not found: $RequestFile"
}

$payload = Get-Content -Path $RequestFile -Raw | ConvertFrom-Json
if (-not $payload.approval_required) {
    Write-Host "No governance approval required for this build. Nothing to notify."
    exit 0
}

if (-not $FlowUrl) {
    Write-GovernanceNote "No Teams notification URL is configured, so no card was sent. The Azure DevOps Environment approval is unaffected and is still waiting on $ApprovalUrl."
    exit 0
}

$request = $payload.request
if (-not $request) {
    throw "Approval request payload is missing the request object."
}

$revision = $request.revision_chain.revision
$fingerprint = ""
if ($request.package.publication_fingerprint) {
    $fingerprint = [string]$request.package.publication_fingerprint.combined_sha256
}

# Flat and small on purpose. The card is a pointer, so it carries what a human
# needs to recognise the change and follow the link -- not the evidence.
$bodyObject = [ordered]@{
    notification_only  = $true
    decision_authority = "azure_devops_environment"
    environment        = $Environment
    approval_url       = $ApprovalUrl
    pull_request_url   = [string]$request.azure_devops.pull_request_url
    pull_request_id    = $request.azure_devops.pull_request_id
    commit_sha         = [string]$request.azure_devops.commit_sha
    requested_by       = [string]$request.requested_by
    approver_group     = [string]$request.approver_group
    revision           = $revision
    reasons            = @($request.governance_changes.reasons)
    changed_paths      = @($request.governance_changes.changed_paths)
    publication_fingerprint_sha256 = $fingerprint
    prior_rejection_comments       = [string]$request.revision_chain.prior_rejection_comments
}

$body = ($bodyObject | ConvertTo-Json -Depth 10)

try {
    Invoke-RestMethod -Method Post -Uri $FlowUrl -Body $body -ContentType "application/json" | Out-Null
    Write-Host "Teams notification sent. The approval itself is pending at $ApprovalUrl."
}
catch {
    Write-GovernanceNote "Teams notification failed: $($_.Exception.Message). The Azure DevOps Environment approval is unaffected and is still waiting on $ApprovalUrl."
}
