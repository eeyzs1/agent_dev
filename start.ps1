$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

Write-Host "=== AI R&D System Quick Start ===" -ForegroundColor Cyan

Write-Host ""
Write-Host "[1/4] Installing Python dependencies..." -ForegroundColor Yellow
pip install -e ".[infra,dev]" --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "Failed to install Python dependencies" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "[2/4] Building frontend..." -ForegroundColor Yellow
Set-Location "$ProjectRoot\frontend"
if (-not (Test-Path "node_modules")) {
    Write-Host "  Installing npm packages..." -ForegroundColor Gray
    npm install --silent 2>$null
}
npx vite build 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Frontend build failed, continuing without static files" -ForegroundColor Yellow
} else {
    Write-Host "  Frontend built successfully" -ForegroundColor Green
}
Set-Location $ProjectRoot

Write-Host ""
Write-Host "[3/4] Running tests..." -ForegroundColor Yellow
python -m pytest tests/ -q --tb=line 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Some tests failed, but continuing..." -ForegroundColor Yellow
} else {
    Write-Host "  All tests passed" -ForegroundColor Green
}

Write-Host ""
Write-Host "[4/4] Starting server at http://localhost:8000 ..." -ForegroundColor Yellow
Write-Host "  API docs: http://localhost:8000/docs" -ForegroundColor Gray
Write-Host "  Dashboard: http://localhost:8000 (if frontend built)" -ForegroundColor Gray
Write-Host "  Press Ctrl+C to stop" -ForegroundColor Gray
Write-Host ""
python run_server.py
