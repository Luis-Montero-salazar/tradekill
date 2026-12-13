@echo off
cd /d %~dp0
if not exist venv ( python -m venv venv && venv\Scripts\pip install -r requirements.txt )
venv\Scripts\python run_backtest.py --years 4 > resultado_backtest.txt 2>&1
type resultado_backtest.txt
pause
