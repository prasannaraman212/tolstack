@echo off
REM One-time setup: creates .venv and installs the dependencies (needs 64-bit Python 3.10 - 3.12 on PATH)
cd /d "%~dp0"
python --version || (echo Python not found on PATH & exit /b 1)
python -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip || exit /b 1
pip install -r requirements.txt || exit /b 1
pip install -e . || exit /b 1
echo.
echo Setup finished. Run run_tolstack.bat to start the app, or "python -m pytest" to run the tests.
