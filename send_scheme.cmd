@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Project Python not found. Set up the KisanVaani virtual environment first.
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 "backend\send_scheme.py" %*
exit /b %errorlevel%
