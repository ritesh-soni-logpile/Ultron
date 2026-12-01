@echo off
setlocal
pushd "%~dp0"
set "PROJECT_DIR=%CD%"
set "TEMP=%PROJECT_DIR%\.cache\tmp"
set "TMP=%PROJECT_DIR%\.cache\tmp"

if not exist ".env" (
    copy ".env.example" ".env" >nul
)

if not exist ".venv\Scripts\pythonw.exe" (
    echo Python environment not found. See README.md for developer setup.
    pause
    popd
    exit /b 1
)

if not exist ".cache\tmp" mkdir ".cache\tmp"
start "" "%PROJECT_DIR%\.venv\Scripts\pythonw.exe" "%PROJECT_DIR%\ultron_launcher.py"
popd
