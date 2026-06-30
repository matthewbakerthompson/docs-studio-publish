param(
    [Parameter(Mandatory = $true)]
    [string]$HistoryDir,

    [Parameter(Mandatory = $true)]
    [int]$PullRequestId,

    [Parameter(Mandatory = $true)]
    [string]$CommitSha
)

$ErrorActionPreference = "Stop"

$result = python -m docs_studio_publish.approval_cli evidence-path `
    --history-dir $HistoryDir `
    --pull-request-id $PullRequestId `
    --commit-sha $CommitSha `
    --json | ConvertFrom-Json

Write-Host "Resolved evidence path: $($result.evidence_path)"
Write-Output $result.evidence_path
