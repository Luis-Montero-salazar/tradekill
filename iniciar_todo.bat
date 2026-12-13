@echo off
cd /d %~dp0
echo Iniciando bot y panel con Docker. Requiere Docker Desktop abierto.
docker compose up -d --build
timeout /t 5 >nul
start http://127.0.0.1:8765
echo Listo. Para detener: docker compose down
pause
