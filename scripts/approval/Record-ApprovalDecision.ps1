param(
    [Parameter(Mandatory = $true)]
    [string]$DecisionFile,

    [string]$HistoryDir = $env:APPROVAL_HISTORY_DIR
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $DecisionFile)) {
    throw "Approval decision file not found: $DecisionFile"
}

$argsList = @(
    "record-decision",
    "--evidence", $DecisionFile,
    "--json"
)

if ($HistoryDir) {
    $argsList += @("--history-dir", $HistoryDir)
}

python -m docs_studio_publish.approval_cli @argsList
