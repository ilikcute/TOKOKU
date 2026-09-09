@echo off
title TOKOKU POS - Inisialisasi Database MySQL
color 0E
echo ========================================================================
echo         TOKOKU POS - INISIALISASI STRUKTUR DATABASE MYSQL
echo ========================================================================
echo.
echo Skrip ini akan membuat database "pos_inventory_db" dan merestore
echo 39 struktur tabel ritel beserta akun login awal:
echo   - Admin : username [admin] ^| password [admin123]
echo   - Kasir : username [kasir] ^| password [kasir123]
echo.

cd /d "%~dp0"

set "SQL_FILE=skema_database_mysql_pos_inventory.sql"
if not exist "%SQL_FILE%" (
    if exist "..\%SQL_FILE%" (
        set "SQL_FILE=..\%SQL_FILE%"
    )
)

if not exist "%SQL_FILE%" (
    echo [X] ERROR: Berkas skema SQL "%SQL_FILE%" tidak ditemukan!
    pause
    exit /b 1
)

set /p DB_HOST="Masukkan Host MySQL [default: localhost]: "
if "%DB_HOST%"=="" set DB_HOST=localhost

set /p DB_PORT="Masukkan Port MySQL [default: 3306]: "
if "%DB_PORT%"=="" set DB_PORT=3306

set /p DB_USER="Masukkan Username MySQL [default: root]: "
if "%DB_USER%"=="" set DB_USER=root

set /p DB_PASS="Masukkan Password MySQL [kosongkan jika tanpa password]: "

echo.
echo [*] Menghubungkan ke MySQL dan merestore database...

python -c "import pymysql, os; conn = pymysql.connect(host='%DB_HOST%', port=%DB_PORT%, user='%DB_USER%', password='%DB_PASS%', autocommit=True); cur = conn.cursor(); cur.execute('CREATE DATABASE IF NOT EXISTS pos_inventory_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;'); cur.execute('USE pos_inventory_db;'); cur.execute('SET FOREIGN_KEY_CHECKS = 0;'); sql = open(r'%SQL_FILE%', encoding='utf-8').read(); stmts = [s.strip() for s in sql.split(';') if s.strip() and not s.strip().startswith('--')]; [cur.execute(s) for s in stmts]; cur.execute('SET FOREIGN_KEY_CHECKS = 1;'); conn.close(); print('[V] SUKSES: Database pos_inventory_db & 39 tabel berhasil direstore!')"

if %errorLevel% equ 0 (
    echo.
    echo ========================================================================
    echo   DATABASE BERHASIL DIINISIALISASI!
    echo   Anda sekarang dapat membuka aplikasi dan login dengan:
    echo     Username : admin
    echo     Password : admin123
    echo ========================================================================
) else (
    echo.
    echo [!] Inisialisasi melalui Python gagal atau Python tidak terdeteksi.
    echo [*] Mencoba alternatif menggunakan utilitas mysql.exe bawaan Laragon/XAMPP...
    mysql -h %DB_HOST% -P %DB_PORT% -u %DB_USER% < "%SQL_FILE%"
    if %errorLevel% equ 0 (
        echo [V] SUKSES melalui mysql command line!
    ) else (
        echo [X] Gagal melakukan inisialisasi. Pastikan service MySQL sudah AKTIF.
    )
)

echo.
pause
