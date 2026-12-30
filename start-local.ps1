# start-local.ps1 — Start the Player Stats Tool locally
# Usage: .\start-local.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $root ".venv\Scripts\python.exe"
$frontendPath = Join-Path $root "frontend"
$vite = Join-Path $frontendPath "node_modules\vite\bin\vite.js"

Write-Host "Starting NFL Player Stats Tool..." -ForegroundColor Cyan

if (-not (Test-Path $python)) {
    throw "Player Stats Tool Python environment not found at $python. See README.md for setup."
}
if (-not (Test-Path $vite)) {
    throw "Frontend dependencies not found. Run npm install in $frontendPath."
}

# Start backend in a new PowerShell window
Write-Host "Starting backend server (localhost:8000)..." -ForegroundColor Green
$backendPath = Join-Path $root "backend"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$backendPath'; & '$python' -m uvicorn main:app --reload --port 8000"

# Give backend a moment to start
Start-Sleep -Seconds 2

# Start frontend in a new PowerShell window
Write-Host "Starting frontend server (localhost:5173)..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$frontendPath'; node node_modules/vite/bin/vite.js"

# Wait for frontend to be ready
Start-Sleep -Seconds 3

# Open browser
Write-Host "Opening browser..." -ForegroundColor Cyan
Start-Process "http://localhost:5173"

Write-Host ""
Write-Host "Player Stats Tool is running!" -ForegroundColor Green
Write-Host "  Frontend: http://localhost:5173" -ForegroundColor White
Write-Host "  Backend:  http://localhost:8000" -ForegroundColor White
Write-Host ""
Write-Host "Close the PowerShell windows to stop the servers." -ForegroundColor Gray
