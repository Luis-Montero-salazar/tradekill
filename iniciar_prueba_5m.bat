@echo off
cd /d %~dp0
set TK_TIMEFRAME=5m
echo MODO PRUEBA: velas de 5 minutos, solo simulacion.
docker compose up -d --build --force-recreate
timeout /t 5 >nul
start http://127.0.0.1:8765
pause
