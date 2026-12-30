# setup.ps1 — First-time setup on Windows. Run from anywhere: .\scripts\setup.ps1
# Requires Python 3.11+ (as `py` or `python`) and Node.js 20+.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Creating Python environment in .venv..." -ForegroundColor Cyan
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv (Join-Path $root ".venv") }
    else { python -m venv (Join-Path $root ".venv") }
    if ($LASTEXITCODE) { throw "Could not create .venv" }
}

Write-Host "Installing backend dependencies..." -ForegroundColor Cyan
& $python -m pip install --upgrade pip
& $python -m pip install -r (Join-Path $root "backend\requirements.txt")
if ($LASTEXITCODE) { throw "pip install failed" }

Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
Push-Location (Join-Path $root "frontend")
try {
    npm install
    if ($LASTEXITCODE) { throw "npm install failed" }
} finally { Pop-Location }

$db = Join-Path $root "backend\data\nfl.duckdb"
if (-not (Test-Path $db)) {
    Write-Host "Building the database from nflverse (several minutes)..." -ForegroundColor Cyan
    Push-Location (Join-Path $root "backend")
    try {
        & $python data/fetch.py
        if ($LASTEXITCODE) { throw "Database build failed" }
    } finally { Pop-Location }
}

Write-Host "`nSetup complete. Start the app with .\start-local.ps1" -ForegroundColor Green
