# Plan de desarrollo de TradeKill

Estado al 14 de diciembre de 2026. Este documento es la guía de trabajo del proyecto. Cada fase termina con criterios de salida medibles: no se avanza a la siguiente sin cumplirlos.

## 1. Punto de partida

- Bot de tendencia (ruptura de canal Donchian de 20 velas, filtro EMA200, stop de 3 ATR, velas de 4h) para Binance.
- Hoy corre en simulación (paper) con 10 USD de capital, sobre BNB, BTC y ETH. Nota: `Config.symbols` en el código solo trae `BNB/USDT`; hay que alinear la configuración con lo que de verdad se está probando.
- Mercado `spot` por defecto (solo long). El short existe solo en futuros y está apagado.
- Riesgo actual: 1% del capital por operación, límite diario de pérdida 2%, kill switch a 10% de drawdown, sin apalancamiento.
- Resultado del backtest de 6 años (BNB, riesgo 1%, sin mínimo de orden): cerca de 4% anual con caída máxima de 13%. Comprar y mantener BNB dio cerca de 49% anual, pero con caída máxima de 72%. Sin las 5 mejores operaciones el resultado es negativo. Es el hallazgo central: **hoy no hay evidencia de que la estrategia gane dinero después de costos**.
- Por qué no había operaciones: con riesgo de 1% y stop a 3 ATR, con 10 USDT la orden salía de unos 2.8 USDT, bajo el mínimo de Binance (cerca de 5 USDT). El PR 5 sube `risk_per_trade` a 5% solo en simulación (aprobado por Luis) para que las órdenes superen el mínimo, siempre con tope de 1x de exposición.
- Meta realista: con 10 USDT, un 10% anual son 1 USDT. El valor de esta etapa es aprender y validar con riesgo mínimo, no ganar dinero. No se sube el capital hasta que la evidencia lo justifique.
- Ya corregido: kill switch persistente y visible, paper con comisión y mínimo de orden, panel que avisa si el bot está parado, CI y revisión por PR.
- Ya existe: panel web local, CI (pytest, lint, sintaxis del panel, backtest sintético, Docker), CODEOWNERS y flujo de PR con agente revisor SQA (`docs/FLUJO_PR.md`).
- Puntos débiles conocidos del código:
  - Con 10 USD y un mínimo de orden de unos 5.5 USDT, el tamaño por riesgo casi nunca cabe; en la práctica el bot opera "todo o nada" o no opera.
  - `SpotExecutor.has_position` depende del id de la orden stop guardado en estado; si el estado se pierde, el bot pierde la pista de la posición.
  - El estado vive en archivos JSON locales (`state/`), sin respaldo ni reconciliación contra el exchange en modo spot.
  - Pocas pruebas (7) y ninguna sobre `executor.py` ni el panel.

## 2. Principios

1. Primero medir, luego operar. Ninguna estrategia pasa a dinero real sin evidencia fuera de muestra.
2. Lo que se prueba es lo que se ejecuta: una sola función `decide()` para backtest, paper y real.
3. El riesgo manda sobre la ganancia. Cambios en `risk.py`, `executor.py`, `config.py`, `.env.example` y `.github/` requieren aprobación de Luis.
4. Nunca claves con permiso de retiro. Las claves solo viven en el `.env` del servidor.
5. Cambios pequeños, un PR por tema, con pruebas, según `docs/FLUJO_PR.md`.

## 3. Fases

### Fase 0. Higiene del repositorio y del flujo (1 semana)

- Ramas abiertas: revisar, fusionar o cerrar `claude/arreglo-panel-blanco` y `claude/project-thread-tqoept` (lo coordina otro hilo).
- Alinear `Config` con la prueba real (símbolos BNB, BTC, ETH, mercado spot, capital inicial de 10 USD en paper).
- Quitar de git los archivos generados (`__pycache__`, `.pytest_cache`) y revisar `.gitignore`.
- Documentar en el README cómo reproducir backtest, paper y panel.

Salida: `main` limpio, sin ramas colgadas, README al día, CI en verde.

### Fase 1. Estabilidad y confiabilidad (2 a 3 semanas)

- Pruebas de `PaperExecutor`, `SpotExecutor` y `ExchangeExecutor` con un exchange simulado (mock de ccxt): apertura, stop, cierre, errores de red, órdenes rechazadas, precisión de cantidades.
- Reconciliación al arrancar: comparar el estado guardado contra balances y órdenes abiertas del exchange; si no coinciden, no operar y avisar.
- Escritura atómica del estado y respaldo diario de `state/`.
- Reintentos con espera creciente en llamadas de red; el bot nunca debe morir por un error de datos.
- Prueba de tamaño mínimo: con 10 USD, definir explícitamente qué hace el bot (no operar, o usar notional mínimo con riesgo mayor, decisión de Luis) y registrarlo.
- Latido y reinicio automático (Docker con `restart: unless-stopped`).
- Detectar huecos de datos y reinicios (el equipo se suspendió unas 13 horas): no operar con datos viejos.
- Stop real en spot que no pueda quedar sin ejecutarse en una caída brusca (orden OCO o stop límite con margen).

Salida: 14 días seguidos de paper sin caídas ni estados inconsistentes; cobertura de pruebas en `executor.py` y `bot.py` sobre los caminos de error.

### Fase 2. Estrategia y backtesting honesto (3 a 4 semanas)

- Arreglar el protocolo antes de buscar mejoras:
  - Datos de BNB, BTC y ETH por separado y en cartera, mínimo 6 años, con comisiones reales (tarifa de BNB, 0.075% por lado) y deslizamiento realista.
  - Separar en entrenamiento y prueba (walk-forward): optimizar en una ventana, validar en la siguiente, repetir.
  - Reportar siempre contra comprar y mantener, con CAGR, drawdown máximo, Sharpe, profit factor, número de operaciones y distribución de resultados.
  - Análisis de sensibilidad: variar cada parámetro (20, 10, 200, 3 ATR) y exigir resultados estables en una vecindad, no un máximo aislado.
  - Prueba de robustez: Monte Carlo remuestreando operaciones y desplazando la fecha de inicio.
- Candidatos a evaluar (uno por vez, cada uno con su PR y su reporte): tamaño por volatilidad objetivo, filtro de régimen (por ejemplo, solo operar si EMA200 sube), velas de 1d en lugar de 4h, salidas por tiempo, cartera con correlación entre BNB, BTC y ETH, short en futuros (solo estudio, sin ejecutar).
- Guardar los reportes en `research/` con datos, parámetros y fecha, para poder reproducirlos.

- Variantes de pocas perillas a probar: marco diario contra 4h, canal de entrada de 20 contra 55, EMA de 100 contra 200, multiplicador de stop de 2 a 4. Usar `research/estudio_estrategia.py` (entrenamiento y validación separados).
- Criterios para aprobar una variante: positiva después de costos en ambas mitades del periodo, al menos 30 operaciones, caída máxima menor a 15%, y que siga positiva al quitar las 5 mejores operaciones.

Salida: una estrategia candidata con, después de costos, retorno mayor que comprar y mantener ajustado por riesgo o drawdown claramente menor, positiva en la mayoría de las ventanas walk-forward. Si ninguna candidata cumple, la conclusión válida es "no hay ventaja" y se decide con Luis si se detiene el proyecto o se cambia de enfoque. Eso también es un resultado.

### Fase 3. Gestión de riesgo (2 semanas, en paralelo a la fase 2)

- Revisar los límites con el capital real: riesgo por operación, límite diario y kill switch calibrados con el drawdown histórico del backtest, no al azar.
- Límite de exposición total entre símbolos correlacionados.
- Protección ante datos malos: precio fuera de rango, velas faltantes, reloj desincronizado.
- Botón de emergencia verificado: cerrar todo y pausar, probado en testnet.
- Revisión de permisos de la clave de API: solo lectura y trading spot, sin retiro, con lista de IPs permitidas.

Salida: documento de límites aprobado por Luis y pruebas automáticas de cada límite (incluido el kill switch y su reinicio manual).

### Fase 4. Observabilidad (2 semanas)

- Registro estructurado de cada decisión (señal, motivo, tamaño, costos) y de cada orden.
- Bitácora de operaciones en CSV o SQLite, con comparación entre lo simulado y lo esperado por el backtest.
- Alertas (Telegram o correo) para: bot detenido, error repetido, kill switch, orden rechazada, posición sin stop.
- Panel: curva de capital, drawdown, operaciones, estado del exchange; sigue siendo solo de pausa y cierre, nunca de configuración.
- Reporte semanal automático: rendimiento real contra backtest.

Salida: ante una falla, Luis se entera en menos de 5 minutos sin abrir el panel.

### Fase 5. Testnet y paso a dinero real (mínimo 8 semanas)

Etapas obligatorias, en orden. No se salta ninguna.

1. **Paper prolongado**: mínimo 8 semanas y al menos 15 operaciones. Criterio: resultado dentro de lo esperado por el backtest (desviación explicable), cero errores de ejecución sin explicación.
2. **Testnet**: mínimo 4 semanas con órdenes reales en Binance Testnet. Criterio: los stops se colocan y se mueven en el exchange, las cantidades respetan precisión y mínimos, la reconciliación detecta una posición borrada a mano.
3. **Live con monto mínimo**: solo con la frase `TK_LIVE_CONFIRM`, capital que Luis acepta perder por completo (empezar con 10 a 50 USD), un símbolo, riesgo reducido.
4. **Escalado**: solo después de 3 meses sin incidentes y con resultado en línea con paper. Aumentos de capital graduales y decididos por Luis.

Criterios para detener o volver atrás (cualquiera basta): kill switch activado, drawdown real mayor que el peor del backtest, una orden sin stop, estado inconsistente con el exchange, resultado muy por debajo del backtest durante 2 meses.

## 4. Roles y reglas de trabajo

- Experto en trading: define hipótesis y criterios, y revisa resultados.
- Programador: implementa cambios en PR pequeños.
- Revisor SQA: revisa cada PR según `docs/FLUJO_PR.md`.
- Luis: aprueba todo cambio en riesgo, ejecución y configuración, y cada paso de fase.
- Los resultados de estudios se guardan en `research/` con fecha y datos usados.
- Riesgos conocidos: sobreajuste, pocas operaciones (un activo a 4h genera pocas señales), peso de comisiones y mínimo de orden con 10 USDT, y fallas operativas (suspensión del equipo, red caída, stop no ejecutado).

## 5. Orden de PRs sugerido

1. Fase 0: limpieza de ramas, `.gitignore`, alinear `Config`, README.
2. Pruebas de ejecutores con exchange simulado.
3. Reconciliación y estado atómico.
4. Marco de backtest con walk-forward y comparación contra comprar y mantener.
5. Reportes de candidatos de estrategia (uno por PR).
6. Alertas y bitácora.
7. Endurecimiento de riesgo y pruebas de límites.
8. Documentación de paso a testnet y live.

## 6. Decisiones que necesita Luis

- Si el proyecto continúa cuando el backtest honesto no muestre ventaja (se recomienda detener la ruta a dinero real en ese caso).
- Canal de alertas (Telegram o correo).
- Capital máximo que acepta perder en la etapa live.

## 7. Aviso

Ningún bot garantiza ganancias. Operar con dinero real puede causar pérdida total del capital. Este plan reduce el riesgo, no lo elimina.
