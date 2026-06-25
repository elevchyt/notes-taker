@echo off
rem Convenience launcher for Note Taker. Runs the venv Python against the package.
rem   note-taker.cmd            -> launches the desktop app (React UI)
rem   note-taker.cmd doctor     -> environment check
rem   note-taker.cmd start      -> headless recording
setlocal
set "DIR=%~dp0"
pushd "%DIR%"

if exist "%DIR%.venv\Scripts\python.exe" (
    "%DIR%.venv\Scripts\python.exe" -m note_taker %*
    set "RC=%ERRORLEVEL%"
) else (
    echo Note Taker is not installed yet.
    echo Run the installer first:
    echo     powershell -ExecutionPolicy Bypass -File "%DIR%install.ps1"
    set "RC=1"
)

popd
endlocal & exit /b %RC%
