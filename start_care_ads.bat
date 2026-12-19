@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ======================================================
echo   GENEROS - SHOPEE CARE ADS WORKBENCH (READ-ONLY)
echo   http://127.0.0.1:8787
echo ======================================================
start "" http://127.0.0.1:8787
".venv\Scripts\python.exe" -m uvicorn app.server:app --host 127.0.0.1 --port 8787
pause
