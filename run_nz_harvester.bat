@echo off
setlocal enabledelayedexpansion

echo =======================================================
echo   New Zealand Small Business Lead Harvester (Parallel)
echo   Shares SERPER_API_KEY & DATABASE_URL - AU Untouched
echo =======================================================

cd /d "%~dp0"

if not exist ".env" (
    echo [ERROR] .env file not found! Please create it with DATABASE_URL and SERPER_API_KEY.
    exit /b 1
)

python --version >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python not found in PATH!
    exit /b 1
)

echo Launching NZ Serper Harvester in parallel window...
start "LeadGen-Google-Serper-Harvester-NZ" /min python scripts/google_serper_harvester_nz.py %*
echo Done. Check logs\serper_harvester_nz.log for live progress.
