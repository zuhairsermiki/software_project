$ErrorActionPreference = "Stop"
$dataDir = Join-Path $env:LOCALAPPDATA "LocalFinanceDocumentAssistant\data"
$processFile = Join-Path $dataDir "run-processes.json"

if (-not (Test-Path $processFile)) {
    Write-Host "No saved application process IDs were found."
    exit 0
}

$processes = Get-Content -Path $processFile -Raw | ConvertFrom-Json
foreach ($processId in @($processes.frontend_pid, $processes.backend_pid)) {
    if ($processId) {
        Stop-Process -Id ([int]$processId) -Force -ErrorAction SilentlyContinue
    }
}
Remove-Item -LiteralPath $processFile
Write-Host "Local Finance Document Assistant stopped."
