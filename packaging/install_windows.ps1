$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "=== NOVA Wallpaper (AuraWall) — Windows Installer ===" -ForegroundColor Cyan

if (Test-Path ".venv\Scripts\python.exe") {
    Write-Host "[0/4] Stopping any running NOVA Wallpaper background instance..."
    .\.venv\Scripts\python.exe main.py --quit 2>$null | Out-Null
    Start-Sleep -Milliseconds 400
} else {
    Write-Host "[1/4] Creating Python virtual environment..."
    python -m venv .venv
}

Write-Host "[2/4] Installing dependencies..."
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt

Write-Host "[3/4] Generating Windows application icon (.ico)..."
$IconPath = Join-Path $PSScriptRoot "aurawall.ico"
@'
import os, sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from aurawall.ui.tray import create_app_icon

app = QApplication.instance() or QApplication(["ico", "-platform", "offscreen"])
icon = create_app_icon()
pm = icon.pixmap(256, 256)
out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
ok = pm.save(str(out), "ICO")
print("ICO_SAVED", ok, out)
'@ | .\.venv\Scripts\python.exe - "$IconPath"

Write-Host "[4/4] Registering Start Menu & Desktop App shortcuts..."
$PythonW = Join-Path $Root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $PythonW)) {
    $PythonW = Join-Path $Root ".venv\Scripts\python.exe"
}
$EntryPy = Join-Path $Root "main.py"

$WshShell = New-Object -ComObject WScript.Shell

$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
New-Item -ItemType Directory -Force -Path $StartMenuDir | Out-Null
$StartShortcut = $WshShell.CreateShortcut((Join-Path $StartMenuDir "NOVA Wallpaper.lnk"))
$StartShortcut.TargetPath = $PythonW
$StartShortcut.Arguments = "`"$EntryPy`""
$StartShortcut.WorkingDirectory = $Root
$StartShortcut.Description = "NOVA Wallpaper — 3D & Live Desktop Wallpaper Engine"
if (Test-Path $IconPath) { $StartShortcut.IconLocation = $IconPath }
$StartShortcut.Save()

$DesktopDir = [Environment]::GetFolderPath("Desktop")
if ($DesktopDir -and (Test-Path $DesktopDir)) {
    $DeskShortcut = $WshShell.CreateShortcut((Join-Path $DesktopDir "NOVA Wallpaper.lnk"))
    $DeskShortcut.TargetPath = $PythonW
    $DeskShortcut.Arguments = "`"$EntryPy`""
    $DeskShortcut.WorkingDirectory = $Root
    $DeskShortcut.Description = "NOVA Wallpaper — 3D & Live Desktop Wallpaper Engine"
    if (Test-Path $IconPath) { $DeskShortcut.IconLocation = $IconPath }
    $DeskShortcut.Save()
}

Write-Host ""
Write-Host "Installation complete!" -ForegroundColor Green
Write-Host "  - Added to Windows Start Menu: NOVA Wallpaper"
Write-Host "  - Added Desktop shortcut: NOVA Wallpaper"
Write-Host "Open Start Menu and type 'NOVA Wallpaper' to launch."
