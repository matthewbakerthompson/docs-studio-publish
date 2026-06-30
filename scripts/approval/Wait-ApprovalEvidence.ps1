param(
    [Parameter(Mandatory = $true)]
    [string]$EvidenceFile,

    [int]$TimeoutMinutes = 240,

    [int]$PollSeconds = 30
)

$ErrorActionPreference = "Stop"

$deadline = (Get-Date).AddMinutes($TimeoutMinutes)

while ((Get-Date) -lt $deadline) {
    if (Test-Path $EvidenceFile) {
        $evidence = Get-Content -Path $EvidenceFile -Raw | ConvertFrom-Json
        $status = [string]$evidence.status
        if ($status -in @("approved", "rejected")) {
            Write-Host "Approval evidence reached terminal status: $status"
            exit 0
        }
    }

    Start-Sleep -Seconds $PollSeconds
}

throw "Timed out waiting for approval evidence at $EvidenceFile"
