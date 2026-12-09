@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (set PY=.venv\Scripts\python.exe) else (set PY=python)
echo [1/2] collection health
%PY% run.py --health
echo.
echo [2/2] news-BTC study (docs\NEWS-SIGNAL-PREREG.md)
%PY% run.py --signal-study
pause
