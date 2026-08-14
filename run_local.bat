@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [1/2] Creating local Python environment...
  python -m venv .venv
  if errorlevel 1 goto :error
  echo [2/2] Installing dependencies...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto :error
)

echo Starting Streamlit at http://localhost:8501 ...
".venv\Scripts\python.exe" -m streamlit run app.py
goto :eof

:error
echo.
echo Startup failed. Please confirm Python 3.12 is installed and available in PATH.
pause
