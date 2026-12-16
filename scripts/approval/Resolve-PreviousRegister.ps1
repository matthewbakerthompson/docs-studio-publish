<#
.SYNOPSIS
    Find the run that holds the publication register this publish continues.

.DESCRIPTION
    Runs after the upload. Nothing here decides whether a publish happens.

    The newest run of main is the wrong place to look. One that failed in Validate
    holds no register, and starting from nothing opens a second chain that
    verifies. So this reads the production environment's deployment history, newest
    first, and takes the first run of this pipeline on this branch that kept a
    register. A deployment that failed or was cancelled counts: the register is
    written after the upload, so such a run often holds the newest one. An earlier
    attempt of this run counts like any other.

    One register, never two merged. Runs that overlapped each wrote the same place
    in the chain, and a register holding both never verifies again.

    Sets two pipeline variables, 0 and empty when there is nothing to continue:

      priorRegisterRun        the run that holds the register
      priorRegisterArtifact   the artifact its newest attempt kept

    and writes the history to -OutputFile. `register_cli record` compares that with
    the register, so a run that is not in it is named rather than forgotten.

    When Azure DevOps cannot answer, the step fails and sets nothing. The steps
    after it then record nothing, because a wrong answer here is a second chain.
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
    [string]$OutputFile,

    [Parameter(Mandatory = $true)]
    [string]$WorkDir,

    [string]$AccessToken = $env:SYSTEM_ACCESSTOKEN
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "AzureDevOpsApi.ps1")

if (-not $AccessToken) {
    throw "No job access token. Map it into the step with 'env: SYSTEM_ACCESSTOKEN: `$(System.AccessToken)'. Without it this build cannot tell which run holds the register."
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$projectUri = "$($CollectionUri.TrimEnd('/'))/$($Project.Trim('/'))"

function Get-HeldRegister {
    <# The register artifact a run kept, or nothing. Nothing when the run is gone. #>
    param([Parameter(Mandatory = $true)][int]$RunId)

    $buildFile = Join-Path $WorkDir "run_$RunId.json"
    $artifactsFile = Join-Path $WorkDir "run_$RunId.artifacts.json"
    $runUri = "$projectUri/_apis/build/builds/$RunId"
    try {
        Save-AdoResponse -Uri "${runUri}?api-version=7.1" -OutFile $buildFile -AccessToken $AccessToken | Out-Null
        Save-AdoResponse -Uri "$runUri/artifacts?api-version=7.1" -OutFile $artifactsFile -AccessToken $AccessToken | Out-Null
    }
    catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 404) { return "" }
        throw
    }
    $held = Invoke-ApprovalCli -Module "register_cli" -Arguments @(
        "held-register",
        "--build", $buildFile,
        "--artifacts", $artifactsFile,
        "--run-id", $RunId,
        "--definition-id", $DefinitionId,
        "--branch", $Branch
    )
    return $held.artifact
}

$deployments = Get-EnvironmentDeployments -ProjectUri $projectUri -Environment $Environment -WorkDir $WorkDir -AccessToken $AccessToken
$history = Invoke-ApprovalCli -Module "register_cli" -Arguments (@(
        "deployment-history",
        "--environment-id", $deployments.Id,
        "--definition-id", $DefinitionId,
        "--output", $OutputFile,
        "--records"
    ) + $deployments.Records)

$priorRun = 0
$artifact = ""
foreach ($run in $history.runs) {
    $artifact = Get-HeldRegister -RunId $run.run_id
    if ($artifact) {
        $priorRun = $run.run_id
        break
    }
    Write-Host "Run $($run.run_id) deployed to '$Environment' and kept no register to continue."
}

if ($priorRun) {
    Write-Host "Continuing the register that run $priorRun kept as $artifact."
}
else {
    Write-Host "No run of this pipeline holds a register."
}
Write-Host "##vso[task.setvariable variable=priorRegisterRun]$priorRun"
Write-Host "##vso[task.setvariable variable=priorRegisterArtifact]$artifact"
