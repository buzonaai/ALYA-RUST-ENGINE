@echo off
setlocal
cd /d "%~dp0"
set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" goto not_set_up
"%VPY%" -c "import sys, struct; sys.exit(0 if sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
if errorlevel 1 goto wrong_python
"%VPY%" alya.py
if errorlevel 1 goto crashed
exit /b 0

:not_set_up
echo Alya is not set up yet. Double-click setup.bat first.
pause
exit /b 1

:wrong_python
echo Alya's environment was not made with Python 3.12 (64-bit). Run setup.bat again to rebuild it.
pause
exit /b 1

:crashed
echo.
echo Alya stopped with an error. The message above says why.
echo The full log is in %APPDATA%\Alya\alya.log
pause
exit /b 1
