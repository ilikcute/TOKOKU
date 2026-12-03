@echo off
title TOKOKU POS - Backend Server Launcher
color 0A
echo ========================================================================
echo                 TOKOKU POS & RETAIL INVENTORY
echo                      BACKEND SERVER LAUNCHER
echo ========================================================================
echo.

cd /d "%~dp0"

:: Cek IP Address Lokal
for /f "tokens=4" %%a in ('route print ^| find " 0.0.0.0"') do (
    set "LOCAL_IP=%%a"
)

echo [i] Direktori Kerja: %CD%
echo [i] Memeriksa status koneksi dan IP Komputer Server...
ipconfig | findstr /i "IPv4"
echo.
echo ------------------------------------------------------------------------
echo [!] CATATAN PENTING UNTUK CLIENT KASIR:
echo     Gunakan salah satu alamat IP di atas pada Setup Kasir Client.
echo     Contoh format: http://IP_SERVER:8000
echo ------------------------------------------------------------------------
echo.
echo [*] Memulai Uvicorn FastAPI Server di 0.0.0.0:8000...
echo     (Tekan Ctrl+C untuk menghentikan server)
echo.

if exist "%~dp0TOKOKU_POS.exe" (
    "%~dp0TOKOKU_POS.exe" --server-only
    goto :done
)

if exist "Scripts\activate.bat" (
    call Scripts\activate.bat
)

python -m uvicorn main:app --host 0.0.0.0 --port 8000 --log-level info

:done
pause
