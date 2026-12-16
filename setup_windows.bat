@echo off
setlocal
cd /d "%~dp0"
echo === Job Email Agent setup ===
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.11 or newer from python.org and enable Add Python to PATH.
  pause
  exit /b 1
)
python --version
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv
  if errorlevel 1 goto failed
)
echo Installing backend dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt
if errorlevel 1 goto blocked
where npm >nul 2>nul
if not errorlevel 1 (
  echo Installing and building React frontend...
  pushd frontend
  call npm install
  call npm run build
  popd
)
if not exist ".env" copy ".env.example" ".env"
if not exist "data" mkdir data
if not exist "uploads" mkdir uploads
echo.
echo Setup complete. Edit .env if needed, then run start_windows.bat.
pause
exit /b 0
:blocked
echo.
echo Python dependency installation failed or was blocked by security policy.
pause
exit /b 1
:failed
echo Virtual environment creation failed.
pause
exit /b 1
