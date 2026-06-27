# Build a single-file NotesTaker.exe with PyInstaller.
#
#   powershell -ExecutionPolicy Bypass -File build_exe.ps1
#
# Output: dist\NotesTaker.exe  (one file, no Python/venv needed to run it).
# The whisper.cpp/llama.cpp binaries and the models are NOT bundled (too large);
# the app downloads them on first run via its Setup tab.
$ErrorActionPreference = 'Stop'

$Dir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $Dir

# Locate Python.
$pythonExe = $null; $pre = @()
if (Get-Command py -ErrorAction SilentlyContinue) { $pythonExe = 'py'; $pre = @('-3') }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $pythonExe = 'python' }
else { Write-Error 'Python 3.9+ not found. Install from https://www.python.org/downloads/'; exit 1 }

$buildVenv = Join-Path $Dir '.build-venv'
$venvPy = Join-Path $buildVenv 'Scripts\python.exe'

if (-not (Test-Path $venvPy)) {
    Write-Host '[1/3] Creating build virtual environment...' -ForegroundColor Cyan
    & $pythonExe @pre -m venv $buildVenv
}

Write-Host '[2/3] Installing dependencies + PyInstaller...' -ForegroundColor Cyan
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r (Join-Path $Dir 'requirements.txt') pyinstaller

# Ensure the React frontend is built (bundled into the exe).
$dist = Join-Path $Dir 'notes_taker\webui\dist'
if (-not (Test-Path (Join-Path $dist 'index.html'))) {
    Write-Host '[2b/3] Building frontend (notes_taker/webui)...' -ForegroundColor Cyan
    & (Join-Path $Dir 'build_frontend.ps1')
}

Write-Host '[3/3] Building NotesTaker.exe (this can take a few minutes)...' -ForegroundColor Cyan
$ico = Join-Path $Dir 'assets\notes-taker.ico'
& $venvPy -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name NotesTaker `
    --icon $ico `
    --add-data "$ico;assets" `
    --add-data "$dist;notes_taker/webui/dist" `
    --collect-all soundcard `
    --collect-all soxr `
    --collect-all soundfile `
    --collect-all uvicorn `
    --collect-all websockets `
    --collect-all anyio `
    --collect-all h11 `
    --collect-all fastapi `
    --collect-all starlette `
    --collect-all pydantic `
    --collect-all pydantic_core `
    --collect-all webview `
    --collect-all clr_loader `
    --collect-all pythonnet `
    --collect-submodules webview `
    --collect-submodules notes_taker `
    --hidden-import clr `
    --paths $Dir `
    (Join-Path $Dir 'app.py')

if (Test-Path (Join-Path $Dir 'dist\NotesTaker.exe')) {
    Write-Host ''
    Write-Host '================================================================' -ForegroundColor Green
    Write-Host 'Built: dist\NotesTaker.exe' -ForegroundColor Green
    Write-Host 'Move it wherever you like and double-click it. On first run, open' -ForegroundColor Green
    Write-Host 'the Setup tab and click "Download Dependencies".' -ForegroundColor Green
    Write-Host '================================================================' -ForegroundColor Green
} else {
    Write-Error 'Build did not produce dist\NotesTaker.exe — see the PyInstaller output above.'
    exit 1
}
