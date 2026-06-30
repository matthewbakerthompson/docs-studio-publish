param(
    [Parameter(Mandatory = $true)]
    [string]$OutputFile,

    [string]$TargetBranch = $env:SYSTEM_PULLREQUEST_TARGETBRANCH,

    [string]$SourceCommit = $env:BUILD_SOURCEVERSION
)

$ErrorActionPreference = "Stop"

if (-not $TargetBranch) {
    throw "TargetBranch is required for pull request change detection."
}

$normalizedTarget = $TargetBranch -replace '^refs/heads/', ''
$baseRef = "origin/$normalizedTarget"

git fetch origin $normalizedTarget 2>$null | Out-Null

$changedPaths = git diff --name-only "$baseRef...$SourceCommit"
if ($LASTEXITCODE -ne 0) {
    throw "Failed to compute changed paths against $baseRef."
}

$directory = Split-Path -Parent $OutputFile
if ($directory -and -not (Test-Path $directory)) {
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}

Set-Content -Path $OutputFile -Value $changedPaths -Encoding UTF8
Write-Host "Wrote $($changedPaths.Count) changed paths to $OutputFile"
