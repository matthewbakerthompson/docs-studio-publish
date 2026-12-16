<#
.SYNOPSIS
    What the scripts in this folder share: reading the Azure DevOps REST API with the
    job's token, and calling the Python commands that interpret the answers.

.DESCRIPTION
    Dot-sourced, not run. Responses are saved as they arrived and parsed only in
    Python, because a round trip through PowerShell objects and ConvertTo-Json
    silently reshapes nested arrays.
#>

function Save-AdoResponse {
    <# Saves one GET response and returns its continuation token, if it has one. #>
    param(
        [Parameter(Mandatory = $true)][string]$Uri,
        [Parameter(Mandatory = $true)][string]$OutFile,
        [Parameter(Mandatory = $true)][string]$AccessToken
    )

    $headers = @{
        Authorization = "Bearer $AccessToken"
        Accept        = "application/json"
    }
    $response = Invoke-WebRequest -Method Get -Uri $Uri -Headers $headers -UseBasicParsing
    [System.IO.File]::WriteAllText($OutFile, $response.Content, (New-Object System.Text.UTF8Encoding($false)))
    return [string]($response.Headers["x-ms-continuationtoken"] | Select-Object -First 1)
}

function Save-AdoList {
    <# Saves every page of a list response and returns the files, in order. #>
    param(
        [Parameter(Mandatory = $true)][string]$Uri,
        [Parameter(Mandatory = $true)][string]$OutFile,
        [Parameter(Mandatory = $true)][string]$AccessToken,
        [int]$MaximumPages = 200
    )

    $pages = @()
    $token = ""
    do {
        if ($pages.Count -ge $MaximumPages) {
            throw "Azure DevOps returned more than $MaximumPages pages for $Uri. Stopping rather than deciding from part of the list."
        }
        $page = "$OutFile.$($pages.Count + 1).json"
        $pageUri = $Uri
        if ($token) { $pageUri += "&continuationToken=$([System.Uri]::EscapeDataString($token))" }
        $token = Save-AdoResponse -Uri $pageUri -OutFile $page -AccessToken $AccessToken
        $pages += $page
    } while ($token)
    return , $pages
}

function Invoke-ApprovalCli {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [string]$Module = "ado_approval_cli"
    )

    $stdout = & python -m "docs_studio_publish.$Module" @Arguments --json | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "python -m docs_studio_publish.$Module $($Arguments[0]) failed with exit code $LASTEXITCODE. Its message is above."
    }
    return $stdout | ConvertFrom-Json
}

function Get-EnvironmentDeployments {
    <# The id of an environment, and the files holding its deployment history. #>
    param(
        [Parameter(Mandatory = $true)][string]$ProjectUri,
        [Parameter(Mandatory = $true)][string]$Environment,
        [Parameter(Mandatory = $true)][string]$WorkDir,
        [Parameter(Mandatory = $true)][string]$AccessToken
    )

    # 7.2-preview.1 is the version Microsoft's reference documents for both calls.
    $environments = Save-AdoList `
        -Uri "$ProjectUri/_apis/pipelines/environments?name=$([System.Uri]::EscapeDataString($Environment))&api-version=7.2-preview.1" `
        -OutFile (Join-Path $WorkDir "environments") `
        -AccessToken $AccessToken
    $found = Invoke-ApprovalCli -Arguments (@("environment-id", "--name", $Environment, "--environments") + $environments)

    $records = Save-AdoList `
        -Uri "$ProjectUri/_apis/pipelines/environments/$($found.environment_id)/environmentdeploymentrecords?api-version=7.2-preview.1" `
        -OutFile (Join-Path $WorkDir "deployments") `
        -AccessToken $AccessToken
    return @{ Id = $found.environment_id; Records = $records }
}
