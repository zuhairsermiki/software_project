$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $root ".venv\Scripts\python.exe"
$vite = Join-Path $root "project\frontend\node_modules\vite\bin\vite.js"

if (-not (Test-Path $python) -or -not (Test-Path $vite)) {
    throw "Run .\scripts\setup_windows.ps1 before starting the application."
}

$node = Get-Command node.exe -ErrorAction SilentlyContinue
if (-not $node) {
    throw "Node.js is missing from PATH. Reopen PowerShell or run setup again."
}

$officeDir = Join-Path $env:ProgramFiles "LibreOffice\program"
$officeExe = Join-Path $officeDir "soffice.exe"
if (Test-Path $officeExe) {
    $env:Path = "$officeDir;$env:Path"
} elseif (-not (Get-Command soffice.exe -ErrorAction SilentlyContinue)) {
    Write-Warning "LibreOffice is not on PATH; DOCX/TXT imports will fail until it is installed."
}

$dataDir = Join-Path $env:LOCALAPPDATA "LocalFinanceDocumentAssistant\data"
$logDir = Join-Path $dataDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$env:LOCAL_FINANCE_DATA_DIR = $dataDir

$backend = Start-Process -FilePath $python `
    -ArgumentList @("-m", "uvicorn", "project.backend.app:app", "--host", "127.0.0.1", "--port", "8000") `
    -WorkingDirectory $root `
    -RedirectStandardOutput (Join-Path $logDir "backend.out.log") `
    -RedirectStandardError (Join-Path $logDir "backend.error.log") `
    -PassThru

$backendReady = $false
for ($attempt = 0; $attempt -lt 45; $attempt++) {
    $backend.Refresh()
    if ($backend.HasExited) {
        throw "Backend exited during startup. Check $logDir\backend.error.log."
    }
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        $backendReady = $true
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $backendReady) {
    Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
    throw "Backend did not become ready. Check $logDir\backend.error.log."
}

$viteArgument = '"' + $vite + '"'
$frontend = Start-Process -FilePath $node.Source `
    -ArgumentList @($viteArgument, "--host", "127.0.0.1", "--port", "5173") `
    -WorkingDirectory (Join-Path $root "project\frontend") `
    -RedirectStandardOutput (Join-Path $logDir "frontend.out.log") `
    -RedirectStandardError (Join-Path $logDir "frontend.error.log") `
    -PassThru

$frontendReady = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    $frontend.Refresh()
    if ($frontend.HasExited) {
        Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
        throw "Frontend exited during startup. Check $logDir\frontend.error.log."
    }
    try {
        $null = Invoke-WebRequest -Uri "http://127.0.0.1:5173/" -TimeoutSec 2 -UseBasicParsing
        $frontendReady = $true
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $frontendReady) {
    Stop-Process -Id $frontend.Id -Force -ErrorAction SilentlyContinue
    Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue
    throw "Frontend did not become ready. Check $logDir\frontend.error.log."
}

$processFile = Join-Path $dataDir "run-processes.json"
@{
    backend_pid = $backend.Id
    frontend_pid = $frontend.Id
} | ConvertTo-Json | Set-Content -Path $processFile -Encoding utf8

Write-Host "Local Finance Document Assistant is running."
Write-Host "UI:  http://127.0.0.1:5173"
Write-Host "API: http://127.0.0.1:8000"
Write-Host "Local documents, chat history and logs: $dataDir"
Start-Process "http://127.0.0.1:5173"
