@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
    python setup_keys.py
) else (
    py setup_keys.py
)
if errorlevel 1 echo Use Python 3.12 or edit .streamlit\secrets.toml manually.
pause
