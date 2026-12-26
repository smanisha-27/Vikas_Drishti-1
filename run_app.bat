@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
where py >nul 2>&1
if errorlevel 1 (
    python -m venv .venv
) else (
    py -m venv .venv
)
if not exist ".venv\Scripts\python.exe" goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m streamlit run app.py
if not errorlevel 1 exit /b
:failed
echo Check the message above. Use Python 3.12 and extract the full project folder.
pause
