@echo off
rem Sets the program up from source: needs Python 3.13 (python.org) on this computer.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3.13) || (set PY=python)
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv || goto :failed
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :failed
call launcher\build.bat || goto :failed
echo.
echo Done. Start the program with "Loadout Scanner.exe".
pause
exit /b 0
:failed
echo.
echo Installation failed: see the message above.
pause
exit /b 1
