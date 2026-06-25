# Build the React frontend into note_taker/webui/dist (committed so installs/exe
# need no Node). Run after changing anything under note_taker/webui/.
$ErrorActionPreference = 'Stop'
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$web = Join-Path $Dir 'note_taker\webui'

if (-not (Test-Path (Join-Path $web 'package.json'))) {
    Write-Error "note_taker/webui not found (frontend not scaffolded)."; exit 1
}

Push-Location $web
try {
    if (Get-Command pnpm -ErrorAction SilentlyContinue) {
        pnpm install
        pnpm build
    } elseif (Get-Command npm -ErrorAction SilentlyContinue) {
        npm install
        npm run build
    } else {
        Write-Error 'Need pnpm or npm on PATH to build the frontend.'; exit 1
    }
} finally {
    Pop-Location
}
Write-Host 'Frontend built -> note_taker/webui/dist' -ForegroundColor Green
