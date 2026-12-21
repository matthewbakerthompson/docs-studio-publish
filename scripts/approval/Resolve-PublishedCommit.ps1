<#
.SYNOPSIS
    Find the commit that was last published, so a publishing build can tell
    whether it changes anything.

.DESCRIPTION
    Runs on the publishing branch. A pull request says "nothing changed, no
    approval needed" in a file its own run wrote, so the publishing build works
    that out for itself instead, by comparing with what is already published.

    The deployment history of the production environment names the runs. Each run's
    timeline says when its upload step ran, and its build record names the commit.
    The newest upload is the answer, whether or not its deployment succeeded: the
    steps that record a publish come after the upload, so a deployment can fail with
    its content live. A run cannot write to that history or to another run's
    timeline, and the checks on the environment decide what may deploy to it.

    Sets one pipeline variable, publishedCommit, also readable from later stages.
    It is empty when nothing has been published yet, or when the run that may have
    published last has been deleted. The build then has nothing to compare with and
    needs an approval. Anything else that goes wrong stops the step.

    The Publish stage runs it again just before the upload, to stop a run that has
    been overtaken:

      -PublishingCommit   this run's own commit. Without -ExpectedCommit it is for
                          an approved publish. The commit that was last published
                          must be this one or come before it, so an older run cannot
                          put older content back.
      -RunId              this run's number, for two commits that have no order.
      -ExpectedCommit     for an unchanged publish, as well. This must still be the
                          commit that was last published, because "unchanged" was an
                          answer about that commit. Or it is this run's own commit
                          by now, when an earlier attempt uploaded it and then
                          failed.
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

    [int]$RunId = 0,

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
    Write-Host "$Reason This build has nothing to compare with, so publishing it needs an approval."
    Set-PublishedCommit ""
    exit 0
}

# A fresh folder, because a run with no build record in it is read as a deleted one.
$runsDir = Join-Path $WorkDir "runs"
if (Test-Path $runsDir) { Remove-Item $runsDir -Recurse -Force }
New-Item -ItemType Directory -Path $runsDir -Force | Out-Null

function Save-Run {
    <# A run's build record, and the timeline of each of its attempts.

    A deleted run answers with its build record and an empty timeline, and later on
    with a 404. Whatever it did not answer with is left out. #>
    param([Parameter(Mandatory = $true)][int]$RunId)

    $runUri = "$projectUri/_apis/build/builds/$RunId"
    $runDir = Join-Path $runsDir $RunId
    New-Item -ItemType Directory -Path $runDir -Force | Out-Null
    try {
        Save-AdoResponse -Uri "${runUri}?api-version=7.1" -OutFile (Join-Path $runDir "build.json") -AccessToken $AccessToken | Out-Null
    }
    catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { return }
        throw
    }
    $timelineFile = Join-Path $runDir "timeline.json"
    Save-AdoResponse -Uri "$runUri/timeline?api-version=7.1" -OutFile $timelineFile -AccessToken $AccessToken | Out-Null
    if ((Get-Item $timelineFile).Length -eq 0) {
        Remove-Item $timelineFile -Force
        return
    }
    $earlier = Invoke-ApprovalCli -Arguments @("earlier-timelines", "--timeline", $timelineFile)
    foreach ($id in $earlier.timeline_ids) {
        Save-AdoResponse -Uri "$runUri/timeline/${id}?api-version=7.1" -OutFile (Join-Path $runDir "timeline.$id.json") -AccessToken $AccessToken | Out-Null
    }
}

$deployments = Get-EnvironmentDeployments -ProjectUri $projectUri -Environment $Environment -WorkDir $WorkDir -AccessToken $AccessToken
$history = @(
    "--environment-id", $deployments.Id,
    "--definition-id", $DefinitionId,
    "--records"
) + $deployments.Records

$candidates = @((Invoke-ApprovalCli -Arguments (@("upload-candidates") + $history)).run_ids)
foreach ($id in $candidates) { Save-Run -RunId $id }
Write-Host "Runs that may have published last: $(if ($candidates) { $candidates -join ', ' } else { 'none' })."

# The newest upload, after any that a deleted run may have made since.
$uploads = @((Invoke-ApprovalCli -Arguments (@("last-uploads", "--runs-dir", $runsDir, "--branch", $Branch) + $history)).uploads)

if ($PublishingCommit -and -not $checking) {
    foreach ($run in $uploads) {
        $has = if ($run.confirmed) { "has published" } else { "has been deleted and may have published" }
        if ($run.commit) {
            # 0 when the first commit comes before the second or is the same one.
            git -C $RepositoryRoot merge-base --is-ancestor $run.commit $PublishingCommit
            if ($LASTEXITCODE -eq 0) { continue }
            git -C $RepositoryRoot merge-base --is-ancestor $PublishingCommit $run.commit
            if ($LASTEXITCODE -eq 0) {
                throw "Run $($run.run_id) $has $($run.commit), which is newer than this run's commit $PublishingCommit. Publishing now would put older content back. If that is what you want, revert the change on main through a pull request."
            }
        }
        # Neither comes before the other: main's history was rewritten, or the run is
        # gone and its commit with it. The run numbers still have an order, and a new
        # run has the highest one, so this can never refuse every publish from then on.
        if ($run.run_id -gt $RunId) {
            throw "Run $($run.run_id) $has after this run was created, and git cannot tell which of the two commits is newer. Publishing now could put older content back. $startAgain"
        }
        Write-Host "Run $($run.run_id) $has before this run was created. Git has no order for the two commits."
    }
    Write-Host "Nothing newer than $PublishingCommit has been published."
    exit 0
}

if ($uploads.Count -eq 0) {
    Complete-WithoutBaseline "This pipeline has not published to '$Environment' yet."
}
$run = $uploads[0]
if (-not $run.confirmed) {
    Complete-WithoutBaseline "Run $($run.run_id) may have published last, and it has been deleted."
}
Write-Host "Last published by run $($run.run_id), from commit $($run.commit)."
if ($checking) {
    if ($ExpectedCommit -and $PublishingCommit -and $run.commit -eq $PublishingCommit) {
        Write-Host "That is this run's own commit, so publishing it again changes nothing."
        exit 0
    }
    if ($run.commit -ne $ExpectedCommit) {
        throw "Something else was published while this run was waiting. It compared itself with commit '$ExpectedCommit', and run $($run.run_id) has published $($run.commit) since. Publishing now would put older content back. $startAgain"
    }
}
Set-PublishedCommit $run.commit
