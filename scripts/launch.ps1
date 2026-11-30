<#
.SYNOPSIS
    Launch CuClip desktop application from the project virtual environment.
#>
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Error "Virtual environment not found. Run .\scripts\setup_windows.ps1 first."
    exit 1
}

.\.venv\Scripts\python.exe -m cuclip @args
