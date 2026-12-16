@echo off
cd /d "%~dp0"
py -3 lancer_gui.py || python lancer_gui.py
if errorlevel 1 pause
