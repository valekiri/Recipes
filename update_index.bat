@echo off
cd /d "%~dp0"
python update_index.py
if errorlevel 1 (
    echo.
    echo Something went wrong. Check the error above.
)
echo.
pause