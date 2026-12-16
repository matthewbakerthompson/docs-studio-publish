<#
.SYNOPSIS
    Find the commit that was last published, so a publishing build can tell
    whether it changes anything.

.DESCRIPTION
    Runs on the publishing branch. A pull request says "nothing changed, no
    approval needed" in a file its own run wrote, so the publishing build works
    that out for itself instead, by comparing with what is already published.

    The newest successful deployment to the production environment names a run,
    and that run's build record names the commit. A run cannot write to that
    history, and the checks on the environment decide what may deploy to it.

    Sets one pipeline variable, publishedCommit, also readable from later stages.
    It is empty when nothing has been published yet, or when the run that last
    published has been deleted. The build then has nothing to compare with and
    needs an approval. Anything else that goes wrong stops the step.

    The Publish stage runs it again just before the upload, to stop a run that has
    been overtaken:

      -ExpectedCommit     for an unchanged publish. This must still be the commit
                          that was last published, because "unchanged" was an
                          answer about that commit.
      -PublishingCommit   for an approved publish. The commit that was last
                          published must be this one or come before it, so an
                          older run cannot put older content back.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$CollectionUri,

    [Parameter(Mandatory = $true)]
    [string]$Project,

    [Parameter(Mandatory = $true)]
    [string]$Environment,

    [Parameter(Mandatory = $true)]
    [int]$DefinitionId,

    [Parameter(Mandatory = $true)]
    [string]$Branch,

    [Parameter(Mandatory = $true)]
    [string]$WorkDir,

    [string]$ExpectedCommit,

    [string]$PublishingCommit,

    # The checkout whose history says which commit came first.
    [string]$RepositoryRoot = ".",

    [string]$AccessToken = $env:SYSTEM_ACCESSTOKEN
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "AzureDevOpsApi.ps1")

if (-not $AccessToken) {
    throw "No job access token. Map it into the step with 'env: SYSTEM_ACCESSTOKEN: `$(System.AccessToken)'. Without it this build cannot tell what was last published."
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$projectUri = "$($CollectionUri.TrimEnd('/'))/$($Project.Trim('/'))"

# Bound, not merely non-empty: an expected commit that arrived blank is a failed
# hand-off from Validate, and has to stop the publish rather than skip the check.
$checking = $PSBoundParameters.ContainsKey("ExpectedCommit")
$startAgain = "Start a new run of this pipeline instead of re-running this one."

function Set-PublishedCommit {
    param([string]$Commit)
    Write-Host "##vso[task.setvariable variable=publishedCommit]$Commit"
    Write-Host "##vso[task.setvariable variable=publishedCommit;isOutput=true]$Commit"
}

function Complete-WithoutBaseline {
    param([Parameter(Mandatory = $true)][string]$Reason)
    if ($checking) {
        throw "$Reason This build was going to publish as unchanged, and there is nothing it can be unchanged from. $startAgain"
    }
    if ($PublishingCommit) {
        Write-Host "$Reason There is nothing newer to publish over."
        exit 0
    }
    Write-Host "$Reason This build has nothing to compare with, so publishing it needs an approval."
    Set-PublishedCommit ""
    exit 0
}

$deployments = Get-EnvironmentDeployments -ProjectUri $projectUri -Environment $Environment -WorkDir $WorkDir -AccessToken $AccessToken
$last = Invoke-ApprovalCli -Arguments (@(
        "last-deployed-run",
        "--environment-id", $deployments.Id,
        "--definition-id", $DefinitionId,
        "--records"
    ) + $deployments.Records)
if (-not $last.run_id) {
    Complete-WithoutBaseline "This pipeline has not published to '$Environment' yet."
}

$buildFile = Join-Path $WorkDir "published_run.json"
try {
    Save-AdoResponse -Uri "$projectUri/_apis/build/builds/$($last.run_id)?api-version=7.1" -OutFile $buildFile -AccessToken $AccessToken | Out-Null
}
catch {
    if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) {
        Complete-WithoutBaseline "Run $($last.run_id) published last, and it has been deleted."
    }
    throw
}

$run = Invoke-ApprovalCli -Arguments @(
    "run-commit",
    "--build", $buildFile,
    "--run-id", $last.run_id,
    "--definition-id", $DefinitionId,
    "--branch", $Branch
)
Write-Host "Last published by run $($run.run_id), from commit $($run.commit)."
if ($checking -and $run.commit -ne $ExpectedCommit) {
    throw "Something else was published while this run was waiting. It compared itself with commit '$ExpectedCommit', and run $($run.run_id) has published $($run.commit) since. Publishing now would put older content back. $startAgain"
}
if ($PublishingCommit) {
    # 0 when the first commit comes before the second or is the same one, 1 when
    # it does not, anything else when git cannot tell. The last case means main's
    # history was rewritten: there is no order left to enforce, and refusing would
    # refuse every publish from then on.
    git -C $RepositoryRoot merge-base --is-ancestor $run.commit $PublishingCommit
    if ($LASTEXITCODE -eq 1) {
        throw "Run $($run.run_id) has published $($run.commit), which is newer than this run's commit $PublishingCommit. Publishing now would put older content back. If that is what you want, revert the change on main through a pull request."
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "The last published commit $($run.commit) is not in this repository's history, so its order cannot be checked."
    }
    Write-Host "Nothing newer than $PublishingCommit has been published."
    exit 0
}
Set-PublishedCommit $run.commit
