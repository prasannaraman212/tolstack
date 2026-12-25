@echo off
REM ======================================================================
REM  Build the standalone Windows app  (needs Python ONLY on this build PC)
REM
REM    build_exe.bat            -> dist\TolStack\TolStack.exe   (one folder, recommended)
REM    build_exe.bat onefile    -> dist\TolStack.exe            (single file, slower start-up)
REM
REM  Result: a self-contained app - the PCs that RUN it need no Python and no other software.
REM ======================================================================
setlocal
cd /d "%~dp0"

python --version >nul 2>&1 || (echo [ERROR] Python 3.10 - 3.12 ^(64-bit^) must be on PATH on the BUILD PC. & exit /b 1)
if not exist .venv\Scripts\python.exe (python -m venv .venv || exit /b 1)
call .venv\Scripts\activate.bat

python -m pip install --upgrade pip || exit /b 1
pip install -r requirements.txt pyinstaller || exit /b 1
pip install -e . || exit /b 1

set TOLSTACK_ONEFILE=
if /i "%~1"=="onefile" set TOLSTACK_ONEFILE=1
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo === Building (this takes a few minutes) ===
pyinstaller --noconfirm --clean tolstack.spec || (echo [ERROR] PyInstaller failed & exit /b 1)

if defined TOLSTACK_ONEFILE (set "EXE=dist\TolStack.exe") else (set "EXE=dist\TolStack\TolStack.exe")
if not exist "%EXE%" (echo [ERROR] %EXE% was not produced & exit /b 1)

echo.
echo === Self-test of the built exe (STEP, tolerances, stack-up, reports, window) ===
if exist "%TEMP%\tolstack_selftest" rmdir /s /q "%TEMP%\tolstack_selftest"
start /wait "" "%EXE%" --selftest --out "%TEMP%\tolstack_selftest"
set RC=%ERRORLEVEL%
if exist "%TEMP%\tolstack_selftest\selftest.log" type "%TEMP%\tolstack_selftest\selftest.log"
if not "%RC%"=="0" (echo. & echo [ERROR] SELF-TEST FAILED - do not distribute this build & exit /b 1)

if not defined TOLSTACK_ONEFILE (
  echo.
  echo === Packing dist\TolStack-windows.zip ===
  powershell -NoProfile -Command "Compress-Archive -Path 'dist\TolStack\*' -DestinationPath 'dist\TolStack-windows.zip' -Force"
)

REM Optional installer: needs Inno Setup 6 (https://jrsoftware.org/isinfo.php)
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" if not defined TOLSTACK_ONEFILE (
  echo.
  echo === Building installer dist\TolStack-Setup.exe ===
  "%ISCC%" installer\TolStack.iss || echo [WARN] installer step failed
)

echo.
echo DONE.  Give users either dist\TolStack-windows.zip (unzip + double-click TolStack.exe)
echo        or dist\TolStack-Setup.exe (if Inno Setup was found).
exit /b 0
