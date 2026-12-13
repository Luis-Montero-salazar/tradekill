# TradeKill

Bot de tendencia para Binance Futures (USDT-M), long y short, multi día, con control de riesgo estricto.

Etapas obligatorias: backtest, paper, testnet, y solo entonces live con una cantidad pequeña.

- Backtest con datos reales: `python run_backtest.py --years 4`
- Paper (simulado, sin claves): doble clic en `iniciar_paper.bat` (Windows) o `./iniciar_paper.sh`
- Testnet: `TK_MODE=testnet` con claves de testnet en `.env`
- Live: bloqueado hasta poner la frase de confirmación en `.env`

Las claves van solo en `.env` de tu computadora, con permiso de trading y SIN permiso de retiro.
Ningún bot garantiza ganancias.

Panel de control (solo en tu computadora): doble clic en `iniciar_panel.bat` y se abre http://127.0.0.1:8765
Muestra capital, posiciones y riesgo, y solo puede pausar el bot o cerrar posiciones. El bot decide solo.
El bot debe estar encendido en otra ventana para que el panel muestre datos.

## Con Docker (recomendado)
- `iniciar_todo.bat`: levanta bot (simulación) y panel. Detener: `docker compose down`.
- `backtest_docker.bat`: backtest con 4 años de datos reales de BNB.
