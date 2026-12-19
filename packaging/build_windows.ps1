$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller

.\.venv\Scripts\pyinstaller.exe `
    --noconfirm `
    --windowed `
    --name "AuraWall" `
    --add-data "aurawall\wallpapers;aurawall\wallpapers" `
    main.py

Write-Host "Windows build complete: $Root\dist\AuraWall\AuraWall.exe" -ForegroundColor Green
