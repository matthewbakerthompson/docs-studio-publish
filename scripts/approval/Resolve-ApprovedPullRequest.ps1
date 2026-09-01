<#
.SYNOPSIS
    Resolve a commit on the publishing branch back to the pull request that
    produced it.

.DESCRIPTION
    This is the step that makes a direct push to the publishing branch fail
    closed. Governance content reaches production through an approved pull
    request; a commit that no completed pull request produced has no approval to
    consume, and this script stops the run before the publish stage has even
    looked for evidence.

    It also yields the pull request's `lastMergeSourceCommit` -- the head of the
    branch at completion. The approval evidence has to name that exact commit, so
    an approval granted for revision 1 cannot be spent on the revision 2 that
    actually merged.

    One POST, carrying two queries. `lastMergeCommit` matches a merge-commit
    completion; `commit` catches the squash and rebase cases where the commit on
    the target branch is newly created. Asking both in one request costs nothing
    and removes a whole class of "worked until someone changed the merge
    strategy" failure.

    Sets two pipeline variables:
      approvedPullRequestId
      approvedMergeSourceCommit
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$CollectionUri,

    [Parameter(Mandatory = $true)]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [string]$RepositoryId,

    [Parameter(Mandatory = $true)]
    [string]$MergeCommit,

    [Parameter(Mandatory = $true)]
    [string]$WorkDir,

    [string]$AccessToken = $env:SYSTEM_ACCESSTOKEN
)

$ErrorActionPreference = "Stop"

if (-not $AccessToken) {
    throw "No job access token. Map it into the step with 'env: SYSTEM_ACCESSTOKEN: `$(System.AccessToken)'. Without it this build cannot tell whether its commit arrived through an approved pull request."
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$queryFile = Join-Path $WorkDir "pull_request_query.json"

$body = @{
    queries = @(
        @{ type = "lastMergeCommit"; items = @($MergeCommit) },
        @{ type = "commit"; items = @($MergeCommit) }
    )
} | ConvertTo-Json -Depth 6

$uri = "$($CollectionUri.TrimEnd('/'))/$($Project.Trim('/'))/_apis/git/repositories/$RepositoryId/pullrequestquery?api-version=7.1"
$headers = @{
    Authorization = "Bearer $AccessToken"
    Accept        = "application/json"
}

Write-Host "Resolving commit $MergeCommit to its pull request."
$response = Invoke-WebRequest -Method Post -Uri $uri -Headers $headers -Body $body -ContentType "application/json" -UseBasicParsing
[System.IO.File]::WriteAllText($queryFile, $response.Content, [System.Text.Encoding]::UTF8)

$stdout = & python -m docs_studio_publish.ado_approval_cli resolve-pull-request `
    --query $queryFile `
    --merge-commit $MergeCommit `
    --json | Out-String
if ($LASTEXITCODE -ne 0) {
    Write-Host "##vso[task.logissue type=error]This commit cannot be traced to a completed pull request, so there is no governance approval to consume. Publishing is refused. If this was a direct push to the publishing branch, revert it and land the change through a pull request."
    exit $LASTEXITCODE
}

$resolved = $stdout | ConvertFrom-Json
Write-Host "Commit $MergeCommit was merged by pull request $($resolved.pull_request_id) at head $($resolved.last_merge_source_commit)."
Write-Host "##vso[task.setvariable variable=approvedPullRequestId]$($resolved.pull_request_id)"
Write-Host "##vso[task.setvariable variable=approvedMergeSourceCommit]$($resolved.last_merge_source_commit)"
