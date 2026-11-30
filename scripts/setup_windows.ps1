<#
.SYNOPSIS
    Reproducible Windows PowerShell setup for CuClip (venv, pinned dependencies, local FFmpeg + eSpeak NG).
#>
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

Write-Host "=== CuClip Windows Setup ===" -ForegroundColor Cyan

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment (.venv)..."
    python -m venv .venv
}

Write-Host "Upgrading pip and installing dependencies..."
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt -e .

Write-Host "Installing portable local FFmpeg (with libass) and eSpeak NG into .\tools\..."
.\.venv\Scripts\python.exe scripts\fetch_tools.py

Write-Host ""
Write-Host "Setup complete! Launch CuClip with:" -ForegroundColor Green
Write-Host "  .\scripts\launch.ps1" -ForegroundColor Yellow
Write-Host "or:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python.exe -m cuclip" -ForegroundColor Yellow
