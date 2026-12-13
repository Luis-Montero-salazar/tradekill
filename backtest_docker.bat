@echo off
cd /d %~dp0
docker compose --profile tools run --rm backtest > resultado_backtest.txt 2>&1
type resultado_backtest.txt
pause
