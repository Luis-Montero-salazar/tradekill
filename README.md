# TradeKill

Bot de tendencia multi día para Binance **Spot**, **solo long** y sin apalancamiento. Por defecto opera BNB/USDT
con velas de 4 h: entra por ruptura de canal Donchian con filtro EMA 200 y sale por canal o por stop (ATR).
El código de futuros (long y short) existe, pero está desactivado por configuración (`market` en `config.py`).

Etapas obligatorias: backtest, paper, testnet, y solo entonces live con una cantidad pequeña.

- Backtest con datos reales: `python run_backtest.py --years 4`
- Paper (simulado, sin claves): doble clic en `iniciar_paper.bat` (Windows) o `./iniciar_paper.sh`
- Testnet: `TK_MODE=testnet` con claves de testnet en `.env`
- Live: bloqueado hasta poner la frase de confirmación en `.env`

Las claves van solo en `.env` de tu computadora, con permiso de trading y SIN permiso de retiro.
Ningún bot garantiza ganancias.

## Ajustes (variables de entorno o `.env`)
- `TK_MODE`: `paper` (por defecto), `testnet` o `live`.
- `TK_TIMEFRAME`: tamaño de vela, `4h` por defecto. `iniciar_prueba_5m.bat` usa `5m` (comparte el estado de paper).
- `TK_PAPER_EQUITY`: capital inicial de la simulación, 10000 por defecto. Solo se aplica a un estado nuevo.

La comisión simulada es 0.1 % por lado en spot, y las órdenes de menos de 5.5 USDT no se abren.

## Cómo se protege
- Riesgo del 1 % por operación; si el día pierde 2 %, no abre más hasta el día siguiente (UTC).
- **Kill switch:** si el capital cae 10 % desde el máximo, deja de abrir operaciones. El bot sigue encendido
  gestionando las abiertas, y el freno sobrevive a reinicios. Para quitarlo tras revisar: detén el bot, borra la
  clave `"guard"` de `state/<modo>.json` y vuelve a iniciarlo. Haz lo mismo si retiras o depositas USDT.
- En testnet/live cada posición lleva un stop en el exchange; si no se puede poner, se vende. Es un stop con
  límite (0.5 % por debajo): en una caída muy brusca puede quedar sin ejecutar, así que vigila la cuenta.
- En paper los stops se revisan con velas de 1 minuto, incluidas las del tiempo que la PC estuvo suspendida.
- Solo abre si la señal es reciente (vela cerrada hace menos de 10 minutos).
- El capital que ve el bot en spot es el USDT de la cuenta más el BNB que él compró (no el que ya tuvieras).

## Panel
Solo en tu computadora: doble clic en `iniciar_panel.bat` y se abre http://127.0.0.1:8765
Muestra capital, posiciones y riesgo, y solo puede pausar el bot o cerrar posiciones. El bot decide solo.
El bot debe estar encendido en otra ventana para que el panel muestre datos.
El historial de operaciones cerradas está en `history` dentro de `state/<modo>.json`.

## Con Docker (recomendado)
- `iniciar_todo.bat`: levanta bot (simulación) y panel. Detener: `docker compose down`.
- `backtest_docker.bat`: backtest con 4 años de datos reales de BNB.
