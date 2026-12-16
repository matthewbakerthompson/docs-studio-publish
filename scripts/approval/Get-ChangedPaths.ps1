param(
    [Parameter(Mandatory = $true)]
    [string]$OutputFile,

    [string]$TargetBranch = $env:SYSTEM_PULLREQUEST_TARGETBRANCH,

    # Compare with exactly this commit instead of with a target branch. The
    # publishing build passes the commit that was last published.
    [string]$BaseCommit = "",

    [string]$SourceCommit = $env:BUILD_SOURCEVERSION
)

$ErrorActionPreference = "Stop"

if ($BaseCommit) {
    $baseRef = $BaseCommit
    $range = @($BaseCommit, $SourceCommit)
}
else {
    if (-not $TargetBranch) {
        throw "TargetBranch is required for pull request change detection."
    }
    $normalizedTarget = $TargetBranch -replace '^refs/heads/', ''
    $baseRef = "origin/$normalizedTarget"
    # Best effort: the checkout already fetched every branch. Quiet rather than
    # redirected, because git reports a normal fetch on stderr and Windows
    # PowerShell turns a redirected stderr line into an error that stops here.
    git fetch --quiet origin $normalizedTarget | Out-Null
    $range = @("$baseRef...$SourceCommit")
}

# A file moved out of a governed folder has to be listed where it was, and a path
# with an accented letter has to start with its folder rather than a quote mark.
$changedPaths = git -c core.quotepath=off diff --name-only --no-renames @range
if ($LASTEXITCODE -ne 0) {
    throw "Failed to compute changed paths against $baseRef."
}

$directory = Split-Path -Parent $OutputFile
if ($directory -and -not (Test-Path $directory)) {
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}

Set-Content -Path $OutputFile -Value $changedPaths -Encoding UTF8
Write-Host "Wrote $($changedPaths.Count) changed paths to $OutputFile"
