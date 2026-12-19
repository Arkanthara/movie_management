@echo off
rem Starts the graphical interface (no console window). Keep this file next to gui.py.
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw gui.py & exit /b)
where pyw >nul 2>nul && (start "" pyw -3 gui.py & exit /b)
echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ (tick "Add Python to PATH").
pause
