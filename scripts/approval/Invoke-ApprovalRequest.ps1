param(
    [Parameter(Mandatory = $true)]
    [string]$RequestFile,

    [Parameter(Mandatory = $true)]
    [string]$FlowUrl,

    [string]$CallbackToken = $env:APPROVAL_CALLBACK_TOKEN
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $RequestFile)) {
    throw "Approval request file not found: $RequestFile"
}

$payload = Get-Content -Path $RequestFile -Raw | ConvertFrom-Json
if (-not $payload.approval_required) {
    Write-Host "Approval not required. Skipping Teams approval request."
    exit 0
}

$request = $payload.request
if (-not $request) {
    throw "Approval request payload is missing the request object."
}

if ($CallbackToken) {
    $request.callback.token = $CallbackToken
}

$body = $request | ConvertTo-Json -Depth 20
$response = Invoke-RestMethod -Method Post -Uri $FlowUrl -Body $body -ContentType "application/json"
Write-Host "Submitted Teams approval request."
$response | ConvertTo-Json -Depth 10
