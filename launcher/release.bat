@echo off
rem Builds dist\LoadoutScanner.zip: the program with its own Python, for computers without one.
cd /d "%~dp0.."
call launcher\build.bat || exit /b 1
".venv\Scripts\python.exe" launcher\make_release.py
