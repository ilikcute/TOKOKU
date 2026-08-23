@echo off
title TOKOKU POS Desktop Station
cd /d "%~dp0"
call .\Scripts\activate.bat
python desktop_app.py
pause
