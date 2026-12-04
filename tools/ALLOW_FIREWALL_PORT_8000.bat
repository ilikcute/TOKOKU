@echo off
title TOKOKU POS - Buka Port Firewall Server
color 0B
echo ========================================================================
echo         TOKOKU POS - PENGATURAN FIREWALL SERVER (PORT 8000 TCP)
echo ========================================================================
echo.
echo Skrip ini akan mengizinkan koneksi masuk dari PC Kasir Client ke Port 8000.
echo [!] Pastikan skrip ini dijalankan dengan klik kanan: "Run as Administrator"
echo.

net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [X] ERROR: Hak akses Administrator diperlukan!
    echo     Silakan klik kanan file ini lalu pilih "Run as administrator".
    echo.
    pause
    exit /b 1
)

echo [*] Menambahkan Inbound Rule ke Windows Firewall...
netsh advfirewall firewall delete rule name="TOKOKU POS Server Port 8000" >nul 2>&1
netsh advfirewall firewall add rule name="TOKOKU POS Server Port 8000" dir=in action=allow protocol=TCP localport=8000 profile=private,domain remoteip=localsubnet description="Mengizinkan kasir client LAN terhubung ke TOKOKU POS FastAPI Server"

if %errorLevel% equ 0 (
    echo.
    echo [V] SUKSES! Port 8000 TCP berhasil dibuka pada Windows Firewall.
    echo     Komputer kasir client sekarang dapat terhubung ke server ini.
) else (
    echo.
    echo [!] Terjadi kendala saat menambahkan firewall rule.
)

echo.
pause
