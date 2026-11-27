# GOMZI BOB — One-Command Startup Script (Flask + Optional CorelDRAW Desktop Bridge)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$VenvPy = Join-Path $RepoRoot "venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    $VenvPy = "python"
}

if (-not $env:CORELDRAW_BRIDGE_TOKEN) {
    $env:CORELDRAW_BRIDGE_TOKEN = [Guid]::NewGuid().ToString("N")
}
$env:CORELDRAW_BRIDGE_URL = "http://127.0.0.1:58112"

Write-Host "[GOMZI BOB] Checking CorelDRAW COM availability..."
& $VenvPy scripts/check_coreldraw.py
if ($LASTEXITCODE -eq 0) {
    Write-Host "[GOMZI BOB] Starting CorelDRAW Desktop Bridge on 127.0.0.1:58112..."
    Start-Process -FilePath $VenvPy -ArgumentList "-m coreldraw_bridge.bridge_server --port 58112" -WindowStyle Minimized
} else {
    Write-Warning "[GOMZI BOB] CorelDRAW desktop is not installed; starting Flask in Protected Mode (Native CDR Mode stays disabled)."
}

Write-Host "[GOMZI BOB] Starting Flask server on http://127.0.0.1:5000 ..."
& $VenvPy app.py
