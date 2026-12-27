@echo off
rem SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
rem SPDX-License-Identifier: MIT
rem Starts the graphical interface without a console window.
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw -m film_library & exit /b)
where pyw >nul 2>nul && (start "" pyw -3 -m film_library & exit /b)
echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ (tick "Add Python to PATH").
pause
