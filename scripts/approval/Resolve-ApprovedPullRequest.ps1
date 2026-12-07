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

    Two hosts are supported, chosen by -Provider (the platform profile's
    repository.host). Azure Repos is asked through its pullrequestquery
    endpoint with the job token. GitHub is asked for the pull requests that
    contain the commit, with a token the pipeline maps in from the variable
    group. Either way the answer is the same JSON file and the same resolver,
    which also binds the pull request to the publishing branch. Azure DevOps
    remains the approval authority on both hosts; only this lookup differs.

    Sets two pipeline variables:
      approvedPullRequestId
      approvedMergeSourceCommit
#>
param(
    [ValidateSet("azure_repos","github")]
    [string]$Provider = "azure_repos",

    # Required for azure_repos only; checked below.
    [string]$CollectionUri,
    [string]$Project,
    [string]$RepositoryId,

    # Required for github only: the API base from repository.api_url, and the
    # owner/name of the repository.
    [string]$ApiUrl,
    [string]$Repository,

    # The publishing branch the pull request must have targeted. Required on
    # both hosts: the resolver refuses a pull request into any other branch.
    [Parameter(Mandatory = $true)]
    [string]$TargetBranch,

    [Parameter(Mandatory = $true)]
    [string]$MergeCommit,

    [Parameter(Mandatory = $true)]
    [string]$WorkDir,

    [string]$AccessToken = $env:SYSTEM_ACCESSTOKEN,
    [string]$GitHubToken = $env:GOVERNANCE_REPOSITORY_TOKEN
)

$ErrorActionPreference = "Stop"

if ($Provider -eq "github") {
    foreach ($required in @("ApiUrl", "Repository")) {
        if (-not (Get-Variable -Name $required -ValueOnly)) {
            throw "-$required is required when -Provider is github."
        }
    }
    # An undeclared variable mapped into `env:` arrives as the literal text
    # `$(NAME)`, not as empty, so that form counts as missing too (the same
    # test as templates/require-variables.yml).
    if ([string]::IsNullOrWhiteSpace($GitHubToken) -or $GitHubToken.Trim() -match '^\$\([A-Za-z0-9_.\-]+\)$') {
        throw "No GitHub token: the secret GOVERNANCE-REPOSITORY-TOKEN has no value. Link the publish variable group that holds it to this pipeline, or set the secret there. The token needs read access to the repository's contents and pull requests. Without it this build cannot tell whether its commit arrived through an approved pull request."
    }
}
else {
    foreach ($required in @("CollectionUri", "Project", "RepositoryId")) {
        if (-not (Get-Variable -Name $required -ValueOnly)) {
            throw "-$required is required when -Provider is azure_repos."
        }
    }
    if (-not $AccessToken) {
        throw "No job access token. Map it into the step with 'env: SYSTEM_ACCESSTOKEN: `$(System.AccessToken)'. Without it this build cannot tell whether its commit arrived through an approved pull request."
    }
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$queryFile = Join-Path $WorkDir "pull_request_query.json"

Write-Host "Resolving commit $MergeCommit to its pull request ($Provider)."
if ($Provider -eq "github") {
    $uri = "$($ApiUrl.TrimEnd('/'))/repos/$Repository/commits/$MergeCommit/pulls"
    $headers = @{
        Authorization          = "Bearer $GitHubToken"
        Accept                 = "application/vnd.github+json"
        "X-GitHub-Api-Version" = "2022-11-28"
    }
    $response = Invoke-WebRequest -Method Get -Uri $uri -Headers $headers -UseBasicParsing
}
else {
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
    $response = Invoke-WebRequest -Method Post -Uri $uri -Headers $headers -Body $body -ContentType "application/json" -UseBasicParsing
}
[System.IO.File]::WriteAllText($queryFile, $response.Content, [System.Text.Encoding]::UTF8)

$stdout = & python -m docs_studio_publish.ado_approval_cli resolve-pull-request `
    --query $queryFile `
    --merge-commit $MergeCommit `
    --provider $Provider `
    --target-branch $TargetBranch `
    --json | Out-String
if ($LASTEXITCODE -ne 0) {
    Write-Host "##vso[task.logissue type=error]This commit cannot be traced to a completed pull request, so there is no governance approval to consume. Publishing is refused. If this was a direct push to the publishing branch, revert it and land the change through a pull request."
    exit $LASTEXITCODE
}

$resolved = $stdout | ConvertFrom-Json
Write-Host "Commit $MergeCommit was merged by pull request $($resolved.pull_request_id) at head $($resolved.last_merge_source_commit)."
Write-Host "##vso[task.setvariable variable=approvedPullRequestId]$($resolved.pull_request_id)"
Write-Host "##vso[task.setvariable variable=approvedMergeSourceCommit]$($resolved.last_merge_source_commit)"
