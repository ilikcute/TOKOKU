@echo off
title TOKOKU - Alat Migrasi Database Produksi
cd /d "%~dp0"

echo ========================================================
echo   TOKOKU POS - ALAT MIGRASI DATABASE PRODUKSI
echo ========================================================
echo.

if exist "dist\Migrasi_Database_Produksi_TOKOKU.exe" (
    echo Menjalankan aplikasi Migrasi Executable (.exe)...
    start "" "dist\Migrasi_Database_Produksi_TOKOKU.exe"
) else if exist "migration_tools\dist\Migrasi_Database_Produksi_TOKOKU.exe" (
    echo Menjalankan aplikasi Migrasi Executable (.exe)...
    start "" "migration_tools\dist\Migrasi_Database_Produksi_TOKOKU.exe"
) else (
    echo Executable belum dikompilasi, menjalankan via Python environment...
    python migration_tools\run_production_migrator.py
)

exit /b 0
