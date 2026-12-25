@echo off
REM Launch TolStack (run setup_windows.bat once first)
call "%~dp0.venv\Scripts\activate.bat"
python -m tolstack %*
