<#
.SYNOPSIS
    Read the Azure DevOps Environment approval that gated this stage and record it
    as governance approval evidence.

.DESCRIPTION
    Runs inside the deployment job that the Environment approval check protects,
    so by the time it executes an authorized human has already approved: Azure
    DevOps refuses the check to anyone outside the environment's configured
    approver set, and the job's steps do not start until it clears. What this
    script adds is the audit record -- who approved, under which approval id --
    and the binding between that decision and the content it was made about.

    Two documented REST calls, in order:

      1. Timeline    GET  _apis/build/builds/{id}/timeline
         The stage's approval id is the `Checkpoint.Approval` record whose parent
         chain reaches the Stage record. There is no predefined variable for it.

      2. Approvals   GET  _apis/pipelines/approvals?approvalIds=..&$expand=steps
         `$expand=steps` is not optional. Without it the response carries a status
         and no `actualApprover`, and an approval with no approver identity leaves
         the author-versus-approver check with nothing to compare.

    Both calls use the job's own OAuth token. Everything after them is a pure
    function of the JSON they returned, which is why the parsing lives in
    docs_studio_publish/ado_approval.py where it is covered by tests.

    Fails closed at every step. A missing token, a stage with no approval record,
    an approval that is not approved, or an approval naming no actual approver all
    stop the run rather than publishing evidence that overstates what happened.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$CollectionUri,

    [Parameter(Mandatory = $true)]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [string]$BuildId,

    [Parameter(Mandatory = $true)]
    [string]$StageName,

    [Parameter(Mandatory = $true)]
    [string]$Environment,

    [Parameter(Mandatory = $true)]
    [string]$RequestFile,

    [Parameter(Mandatory = $true)]
    [string]$OutputFile,

    [Parameter(Mandatory = $true)]
    [string]$WorkDir,

    [string]$RunUrl = "",

    [string]$SourceCommit = "",

    [string]$HistoryDir = "",

    [string]$AccessToken = $env:SYSTEM_ACCESSTOKEN
)

$ErrorActionPreference = "Stop"

if (-not $AccessToken) {
    throw "No job access token. Map it into the step with 'env: SYSTEM_ACCESSTOKEN: `$(System.AccessToken)'. Without it the approver identity cannot be read, and an approval whose approver is unknown is not evidence."
}

if (-not (Test-Path $RequestFile)) {
    throw "Pending approval request not found at $RequestFile. It is produced by the Validate stage and downloaded as the 'approval-request' artifact."
}

function Invoke-AdoJson {
    param(
        [Parameter(Mandatory = $true)][string]$Uri,
        [Parameter(Mandatory = $true)][string]$OutFile,
        [string]$Method = "Get",
        [string]$Body = $null
    )

    $headers = @{
        Authorization = "Bearer $AccessToken"
        Accept        = "application/json"
    }

    # Invoke-WebRequest rather than Invoke-RestMethod: the response is handed
    # straight to Python, and a round trip through PowerShell objects and back
    # through ConvertTo-Json silently reshapes nested arrays.
    if ($Body) {
        $response = Invoke-WebRequest -Method $Method -Uri $Uri -Headers $headers -Body $Body -ContentType "application/json" -UseBasicParsing
    }
    else {
        $response = Invoke-WebRequest -Method $Method -Uri $Uri -Headers $headers -UseBasicParsing
    }

    [System.IO.File]::WriteAllText($OutFile, $response.Content, [System.Text.Encoding]::UTF8)
    return $OutFile
}

function Invoke-ApprovalCli {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)

    $stdout = & python @Arguments | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "python -m docs_studio_publish.ado_approval_cli $($Arguments[2]) failed with exit code $LASTEXITCODE."
    }
    return $stdout | ConvertFrom-Json
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$base = "$($CollectionUri.TrimEnd('/'))/$($Project.Trim('/'))"
$timelineFile = Join-Path $WorkDir "build_timeline.json"
$approvalsFile = Join-Path $WorkDir "environment_approval.json"

Write-Host "Reading the build timeline for run $BuildId."
Invoke-AdoJson -Uri "$base/_apis/build/builds/$BuildId/timeline?api-version=7.1" -OutFile $timelineFile | Out-Null

$resolved = Invoke-ApprovalCli -Arguments @(
    "-m", "docs_studio_publish.ado_approval_cli", "approval-id",
    "--timeline", $timelineFile,
    "--stage", $StageName,
    "--json"
)
$approvalId = $resolved.approval_id
Write-Host "Stage '$StageName' was gated by approval $approvalId."

# $expand is single-quoted so PowerShell does not read it as a variable.
$approvalsUri = "$base/_apis/pipelines/approvals?approvalIds=$approvalId" + '&$expand=steps' + "&api-version=7.1"
Invoke-AdoJson -Uri $approvalsUri -OutFile $approvalsFile | Out-Null

$cliArgs = @(
    "-m", "docs_studio_publish.ado_approval_cli", "record-approval",
    "--approvals", $approvalsFile,
    "--approval-id", $approvalId,
    "--request", $RequestFile,
    "--environment", $Environment,
    "--run-id", $BuildId,
    "--run-url", $RunUrl,
    "--source-commit", $SourceCommit,
    "--output", $OutputFile,
    "--json"
)
if ($HistoryDir) {
    $cliArgs += @("--history-dir", $HistoryDir)
}

$decision = Invoke-ApprovalCli -Arguments $cliArgs
Write-Host "Recorded governance approval $($decision.approval_id) by $($decision.approver)."
Write-Host "Evidence written to $($decision.output)."
