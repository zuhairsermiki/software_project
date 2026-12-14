param(
    [switch]$DownloadModel
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $root

function Invoke-Checked {
    param(
        [string]$Command,
        [string[]]$Arguments,
        [string]$Description
    )

    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Description failed with exit code $LASTEXITCODE."
    }
}

try {
    $pythonLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if (-not $pythonLauncher) {
        throw "Install Python 3.11 and its 'py' launcher, then reopen PowerShell."
    }
    Invoke-Checked $pythonLauncher.Source @("-3.11", "--version") "Python check"

    $node = Get-Command node.exe -ErrorAction SilentlyContinue
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $node -or -not $npm) {
        throw "Install Node.js 22 or later, then reopen PowerShell."
    }
    $nodeVersion = (& $node.Source --version).Trim().TrimStart("v")
    $nodeMajor = [int](($nodeVersion -split "\.")[0])
    if ($nodeMajor -lt 22) {
        throw "Node.js 22 or later is required; found $nodeVersion."
    }

    $python = Join-Path $root ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        Invoke-Checked $pythonLauncher.Source @("-3.11", "-m", "venv", ".venv") "Virtual environment creation"
    }

    Invoke-Checked $python @("-m", "pip", "install", "--upgrade", "pip") "pip upgrade"
    Invoke-Checked $python @(
        "-m", "pip", "install",
        "--extra-index-url", "https://download.pytorch.org/whl/cpu",
        "torch==2.6.0+cpu"
    ) "CPU PyTorch installation"
    Invoke-Checked $python @(
        "-m", "pip", "install",
        "-r", "project/requirements.txt",
        "-r", "project/model/requirements.txt"
    ) "Application dependency installation"
    Invoke-Checked $npm.Source @("ci", "--prefix", "project/frontend") "Frontend dependency installation"

    $officeExe = Join-Path $env:ProgramFiles "LibreOffice\program\soffice.exe"
    if (-not (Test-Path $officeExe) -and -not (Get-Command soffice.exe -ErrorAction SilentlyContinue)) {
        Write-Warning "Install LibreOffice with 'winget install --exact --id TheDocumentFoundation.LibreOffice' to enable DOCX/TXT import."
    }

    if ($DownloadModel) {
        Invoke-Checked $python @("project/model/download_model.py") "Model download and checksum verification"
    }

    Write-Host "Setup complete. Run .\scripts\start_windows.ps1 to launch the app."
    if (-not $DownloadModel) {
        Write-Host "For document Q&A, run .\scripts\setup_windows.ps1 -DownloadModel once to download the model."
    }
}
finally {
    Pop-Location
}
