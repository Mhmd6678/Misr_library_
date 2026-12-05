@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo تجهيز نظام المكتبة...
python -m pip install -q -r requirements.txt
python -m flask --app run seed
python run.py
pause
