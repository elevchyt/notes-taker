# Build the Windows installer (installer\Output\NotesTakerSetup.exe) with Inno Setup.
# Builds NotesTaker.exe first if it's missing.
#
#   powershell -ExecutionPolicy Bypass -File build_installer.ps1
$ErrorActionPreference = 'Stop'
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Definition

# 1. Ensure the app exe exists.
if (-not (Test-Path (Join-Path $Dir 'dist\NotesTaker.exe'))) {
    Write-Host 'NotesTaker.exe not found - building it first...' -ForegroundColor Cyan
    & (Join-Path $Dir 'build_exe.ps1')
}

# 2. Locate the Inno Setup compiler.
$iscc = $null
$cands = @(
    "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
)
foreach ($c in $cands) { if (Test-Path $c) { $iscc = $c; break } }
if (-not $iscc) { $iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source }
if (-not $iscc) {
    Write-Error 'Inno Setup (ISCC.exe) not found. Install it: winget install JRSoftware.InnoSetup'
    exit 1
}

# 3. Compile.
Write-Host "Compiling installer with $iscc ..." -ForegroundColor Cyan
& $iscc (Join-Path $Dir 'installer\notes-taker.iss')

$out = Join-Path $Dir 'installer\Output\NotesTakerSetup.exe'
if (Test-Path $out) {
    $mb = (Get-Item $out).Length / 1MB
    Write-Host ''
    Write-Host '================================================================' -ForegroundColor Green
    Write-Host ("Installer built: {0}  ({1:N1} MB)" -f $out, $mb) -ForegroundColor Green
    Write-Host 'Per-user install (no admin); creates Start Menu + optional Desktop' -ForegroundColor Green
    Write-Host 'shortcuts and an uninstaller. Models download on first run.' -ForegroundColor Green
    Write-Host '================================================================' -ForegroundColor Green
} else {
    Write-Error 'Installer was not produced - see ISCC output above.'
    exit 1
}
