<#
.SYNOPSIS
    Ask Azure DevOps which run of a pull request was approved, and by whom.

.DESCRIPTION
    Runs in the publishing build, before it downloads any evidence. A run of a
    pull request can publish whatever artifact it likes, so the evidence is
    taken only from the run named here, and the gate compares it with the
    approval recorded here.

      1. The deployment history of the approval environment lists the runs that
         passed its checks.
      2. The builds of the pull request's merge ref say which of those belong to
         this pull request and finished cleanly. The newest one is used.
      3. That run's timeline gives the approval id, and the approvals API gives
         the decision and the approver.

    Writes the confirmed approval to -OutputFile and sets one pipeline variable,
    approvedRunId. Stops the step when no such run exists.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$CollectionUri,

    [Parameter(Mandatory = $true)]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [string]$Environment,

    [Parameter(Mandatory = $true)]
    [string]$StageName,

    [Parameter(Mandatory = $true)]
    [int]$DefinitionId,

    [Parameter(Mandatory = $true)]
    [int]$PullRequestId,

    [Parameter(Mandatory = $true)]
    [string]$OutputFile,

    [Parameter(Mandatory = $true)]
    [string]$WorkDir,

    [string]$AccessToken = $env:SYSTEM_ACCESSTOKEN
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "AzureDevOpsApi.ps1")

if (-not $AccessToken) {
    throw "No job access token. Map it into the step with 'env: SYSTEM_ACCESSTOKEN: `$(System.AccessToken)'. Without it this build cannot check the approval with Azure DevOps."
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$projectUri = "$($CollectionUri.TrimEnd('/'))/$($Project.Trim('/'))"

$deployments = Get-EnvironmentDeployments -ProjectUri $projectUri -Environment $Environment -WorkDir $WorkDir -AccessToken $AccessToken
$branch = [System.Uri]::EscapeDataString("refs/pull/$PullRequestId/merge")
$builds = Save-AdoList `
    -Uri "$projectUri/_apis/build/builds?definitions=$DefinitionId&branchName=$branch&statusFilter=completed&resultFilter=succeeded&api-version=7.1" `
    -OutFile (Join-Path $WorkDir "builds") `
    -AccessToken $AccessToken

$which = @(
    "--environment-id", $deployments.Id,
    "--definition-id", $DefinitionId,
    "--pull-request-id", $PullRequestId
) + @("--records") + $deployments.Records + @("--builds") + $builds

$run = Invoke-ApprovalCli -Arguments (@("approved-run") + $which)

$timelineFile = Join-Path $WorkDir "approved_run_timeline.json"
Save-AdoResponse -Uri "$projectUri/_apis/build/builds/$($run.run_id)/timeline?api-version=7.1" -OutFile $timelineFile -AccessToken $AccessToken | Out-Null
$approval = Invoke-ApprovalCli -Arguments @("approval-id", "--timeline", $timelineFile, "--stage", $StageName)

# $expand is single-quoted so PowerShell does not read it as a variable.
$approvalsFile = Join-Path $WorkDir "approved_run_approval.json"
$approvalsUri = "$projectUri/_apis/pipelines/approvals?approvalIds=$($approval.approval_id)" + '&$expand=steps' + "&api-version=7.1"
Save-AdoResponse -Uri $approvalsUri -OutFile $approvalsFile -AccessToken $AccessToken | Out-Null

$confirmed = Invoke-ApprovalCli -Arguments (@("confirm-approval") + $which + @(
        "--timeline", $timelineFile,
        "--approvals", $approvalsFile,
        "--environment", $Environment,
        "--stage", $StageName,
        "--output", $OutputFile
    ))
Write-Host "Azure DevOps confirms approval $($confirmed.approval_id) on run $($confirmed.run_id) of pull request $PullRequestId."
Write-Host "##vso[task.setvariable variable=approvedRunId]$($confirmed.run_id)"
