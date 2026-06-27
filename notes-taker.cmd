@echo off
rem Convenience launcher for NotesTaker. Runs the venv Python against the package.
rem   notes-taker.cmd            -> launches the desktop app (React UI)
rem   notes-taker.cmd doctor     -> environment check
rem   notes-taker.cmd start      -> headless recording
setlocal
set "DIR=%~dp0"
pushd "%DIR%"

if exist "%DIR%.venv\Scripts\python.exe" (
    "%DIR%.venv\Scripts\python.exe" -m notes_taker %*
    set "RC=%ERRORLEVEL%"
) else (
    echo NotesTaker is not installed yet.
    echo Run the installer first:
    echo     powershell -ExecutionPolicy Bypass -File "%DIR%install.ps1"
    set "RC=1"
)

popd
endlocal & exit /b %RC%
