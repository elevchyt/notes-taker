# Note Taker bootstrap installer for Windows.
# Usage:  powershell -ExecutionPolicy Bypass -File install.ps1 [-- <install.py args>]
$ErrorActionPreference = 'Stop'

$Dir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $Dir

# Locate a Python launcher.
$pythonExe = $null
$pre = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonExe = 'py'; $pre = @('-3')
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonExe = 'python'
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    $pythonExe = 'python3'
} else {
    Write-Error 'Python 3.9+ was not found. Install it from https://www.python.org/downloads/ (tick "Add to PATH").'
    exit 1
}

Write-Host "Using Python launcher: $pythonExe $pre" -ForegroundColor Cyan
& $pythonExe @pre "install.py" @args
exit $LASTEXITCODE
