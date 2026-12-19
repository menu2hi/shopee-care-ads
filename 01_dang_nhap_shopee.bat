@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ======================================================
echo   DANG NHAP SHOPEE SELLER CENTER (LUU PHIEN CHROME)
echo ======================================================
".venv\Scripts\python.exe" -m app.downloader --login-only
pause
