<#
.SYNOPSIS
    Build the standalone Windows desktop executable (dist\CuClip\CuClip.exe) with PyInstaller.
#>
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path ".venv\Scripts\pyinstaller.exe")) {
    Write-Error "PyInstaller not found in .venv. Run .\scripts\setup_windows.ps1 first."
    exit 1
}

# Ensure brand & overlay icons are freshly generated in assets/ before packaging
.\.venv\Scripts\python.exe -c "from cuclip.brand import ensure_brand_assets, ensure_overlay_icons; from cuclip.config import get_brand_dir, get_icons_dir, get_app_root; ensure_brand_assets(get_brand_dir(), get_app_root()); ensure_overlay_icons(get_icons_dir())"

Write-Host "Building CuClip Windows distribution..." -ForegroundColor Cyan
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\cuclip.spec
if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller failed (exit $LASTEXITCODE). If CuClip.exe is currently open, close it and retry."
    exit $LASTEXITCODE
}

if (Test-Path "dist\CuClip\CuClip.exe") {
    Write-Host "Build succeeded: dist\CuClip\CuClip.exe" -ForegroundColor Green
} else {
    Write-Error "PyInstaller build failed: CuClip.exe not found."
    exit 1
}
