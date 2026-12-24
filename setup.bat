@echo off
setlocal EnableExtensions
title Alya setup
cd /d "%~dp0"
set "PY="
set "VPY=%~dp0.venv\Scripts\python.exe"
set "STEP=starting"

echo.
echo  ==============================================================
echo    ALYA SETUP
echo    Alya needs Python 3.12, 64-bit. This script finds it, creates
echo    a private environment called .venv for Alya only, and installs
echo    everything there. Nothing is installed into your whole system.
echo  ==============================================================
echo.

echo Step 1 of 6: looking for Python 3.12 (64-bit)...
set "STEP=finding Python 3.12 (64-bit)"
py -3.12-64 -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3.12-64"
if defined PY goto found_python
py -3.12 -c "import struct, sys; sys.exit(0 if sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3.12"
if defined PY goto found_python
goto no_python

:found_python
%PY% -c "import sys, platform; print('  Found Python', platform.python_version(), platform.architecture()[0], '-', sys.executable)"
echo.

echo Step 2 of 6: preparing Alya's private environment (.venv)...
set "STEP=creating the .venv environment"
if not exist "%VPY%" goto make_venv
"%VPY%" -c "import sys, struct; sys.exit(0 if sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8 else 1)" >nul 2>nul
if not errorlevel 1 goto venv_ready
echo   The existing .venv was made with a different Python. Rebuilding it with Python 3.12...
rmdir /s /q ".venv"
if exist ".venv" goto failed

:make_venv
%PY% -m venv ".venv"
if errorlevel 1 goto failed

:venv_ready
echo   .venv is ready.
echo.

echo Step 3 of 6: upgrading pip, setuptools and wheel...
set "STEP=upgrading pip, setuptools and wheel"
"%VPY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto failed
echo.

echo Step 4 of 6: installing the required packages. This takes a few minutes.
echo   The packages with compiled parts (PyAudio, pygame-ce, numpy, psutil, Pillow)
echo   must come as ready-made files. If one is missing, setup stops and names it.
set "STEP=installing the required packages (requirements.txt)"
"%VPY%" -m pip install --prefer-binary --only-binary=PyAudio,pygame-ce,numpy,psutil,Pillow -r requirements.txt
if errorlevel 1 goto failed
echo   Required packages installed.
echo.

echo Step 5 of 6: optional features (Spotify, YouTube, brightness, local AI, WhatsApp alerts).
echo   If an optional package does not install, Alya still runs and that feature stays off.
set "STEP=installing optional packages"
"%VPY%" -m pip install --prefer-binary -r requirements-optional.txt
if errorlevel 1 echo   Some optional features did not install. Step 6 lists them.
"%VPY%" -m pip install --prefer-binary -r requirements-optional-windows.txt
if errorlevel 1 echo   WhatsApp notification support did not install. Step 6 lists it.
echo.

echo Step 6 of 6: checking that every required package really loads...
set "STEP=checking the installed packages (verify_install.py)"
"%VPY%" verify_install.py
if errorlevel 1 goto failed
echo.

echo  Alya's brain runs on Groq, which is free. Get a key at https://console.groq.com/keys
if defined GROQ_API_KEY goto key_present
set "GROQ_KEY="
set /p "GROQ_KEY=Paste your Groq API key and press Enter (press Enter alone to skip): "
if not defined GROQ_KEY goto key_skipped
setx GROQ_API_KEY "%GROQ_KEY%" >nul
if errorlevel 1 goto key_failed
set "GROQ_KEY="
echo   Key saved for your Windows account only.
goto done

:key_present
echo   A Groq key is already set on this PC.
goto done

:key_skipped
echo   No key entered. Alya cannot answer questions until you add one. Run setup.bat again to add it.
goto done

:key_failed
set "GROQ_KEY="
echo   Windows would not save the key. Add GROQ_API_KEY yourself in Environment Variables, then start Alya.
goto done

:no_python
echo.
echo  Python 3.12 (64-bit) was not found on this PC.
echo  Versions the Windows Python launcher can see:
py -0p 2>nul
if errorlevel 1 echo    none - the Windows Python launcher 'py' is not installed
echo.
echo  How to fix it:
echo    1. Open https://www.python.org/downloads/windows/
echo    2. Download the newest 3.12.x "Windows installer (64-bit)".
echo    3. Run it. Tick "Add python.exe to PATH" and keep "py launcher" ticked.
echo    4. Close this window and run setup.bat again.
echo.
echo  Do not use Python 3.14 for Alya. Its audio and game packages have no ready-made
echo  files for 3.14 yet, so the install would fail.
set "STEP=finding Python 3.12 (64-bit)"
goto failed

:failed
echo.
echo  ==============================================================
echo   SETUP STOPPED.
echo   Step that failed: %STEP%
echo   Read the lines above. The line starting with ERROR names the package.
echo   The check below lists every required package that did not load.
echo  ==============================================================
if exist "%VPY%" "%VPY%" verify_install.py
echo.
pause
exit /b 1

:done
echo.
echo  Setup finished. Double-click run_alya.bat to start Alya.
echo.
pause
exit /b 0
