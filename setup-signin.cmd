@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 setup_signin.py
if errorlevel 1 exit /b 1
