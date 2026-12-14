# Plan de desarrollo de TradeKill

Estado al 14 de diciembre de 2026. Solo simulación. Nada de esto es asesoría financiera.

## Punto de partida (diagnóstico)
- Capital de prueba: 10 USDT en spot de Binance, solo long, sin apalancamiento. Activo: BNB/USDT, velas de 4h.
- Por qué no había operaciones: con riesgo de 1% por operación y un stop a 3 ATR, la orden salía de unos 2.8 USDT, bajo el mínimo de Binance (cerca de 5 USDT). El 99% de las señales se bloqueaban. Además hoy no hay señal: BNB necesita subir cerca de 19% para romper su máximo de 20 velas y la media de 200.
- Resultado de 6 años de backtest: cerca de 4% anual con caída máxima de 13% (riesgo 1%, sin mínimo de orden). Comprar y mantener BNB dio cerca de 49% anual, pero con caída máxima de 72%. Sin las 5 mejores operaciones el resultado es negativo: no hay ventaja demostrada.
- Lo que sí se corrigió: kill switch persistente y visible, paper con comisión y mínimo de orden, panel que avisa si el bot está parado, CI y revisión por PR.

## Meta realista
Con 10 USDT, un 10% anual son 1 USDT. El valor del proyecto en esta etapa es **aprender y validar con riesgo mínimo**, no ganar dinero. La regla es: no se sube el capital hasta que la evidencia lo justifique.

## Fases y criterios de paso

### Fase 1. Simulación creíble (ahora)
- Riesgo por operación de 5% (cambio de este PR) para que con 10 USDT las órdenes superen el mínimo. El capital máximo expuesto por operación sigue topado a 1x, sin apalancamiento.
- Paper con capital inicial de 10 USDT, comisión spot de 0.10% por lado (0.075% pagando con BNB), deslizamiento de 0.05% y mínimo de orden aplicado.
- Probar BNB, BTC y ETH con las mismas reglas para tener más operaciones. Es una hipótesis, no una prueba.
- Salida de la fase: 4 semanas de paper sin errores, sin huecos de datos y con el panel mostrando todo.

### Fase 2. Evidencia estadística
- Descargar 6 años de BNB, BTC y ETH y correr `research/estudio_estrategia.py` (incluye separación entrenamiento y validación).
- Probar variantes de pocas perillas: marco diario contra 4h, canal de entrada de 20 contra 55, EMA de 100 contra 200, multiplicador de stop de 2 a 4.
- Criterios para aprobar una variante: resultado positivo después de costos en ambas mitades del periodo, al menos 30 operaciones, caída máxima menor a 15%, y que siga positiva al quitar las 5 mejores operaciones.
- Si ninguna variante pasa, se dice con claridad y el proyecto sigue como herramienta de aprendizaje, sin pasar a dinero real.

### Fase 3. Robustez operativa
- Stop real en spot que no pueda quedar sin ejecutarse en una caída brusca (orden OCO o stop límite con margen).
- Reconciliación con el exchange al arrancar: saldos, órdenes abiertas y posiciones que el bot no conoce.
- Detectar huecos de datos y reinicios (el equipo se suspendió unas 13 horas) y no operar con datos viejos.
- Alertas simples (correo o mensaje) cuando el bot esté parado, con error o con kill switch activo.
- Pruebas automáticas de cada regla de riesgo y de cada camino de error en `tests/`.

### Fase 4. Testnet
- Mínimo 4 semanas en testnet de Binance con claves sin permiso de retiro.
- Salida: cero órdenes sin stop, cero diferencias entre el estado del bot y el del exchange.

### Fase 5. Dinero real, solo si las fases 2 a 4 pasan
- Empezar con 10 USDT, sin reinvertir al inicio.
- Salida inmediata si la caída llega a 10% o si hay un solo comportamiento inesperado.
- Cualquier aumento de capital necesita una decisión explícita de Luis y evidencia nueva.

## Equipo y roles
- Experto en trading: define hipótesis, criterios y revisa resultados (este hilo).
- Programador: implementa cambios por PR pequeño.
- Revisor SQA: revisa cada PR según `docs/FLUJO_PR.md`.
- Luis: aprueba todo cambio en riesgo, ejecución, configuración y paso de fase.

## Reglas de trabajo
- Un PR por tema, con prueba que lo cubra.
- Los cambios en `risk.py`, `executor.py`, `config.py`, `.env.example` y `.github/` esperan aprobación de Luis.
- Los resultados de estudios se guardan en `research/` con la fecha y los datos usados, para poder repetirlos.

## Riesgos conocidos
- Sobreajuste: probar muchas combinaciones siempre encuentra una que se ve bien en el pasado. Por eso se exige validación en datos separados.
- Pocas operaciones: una estrategia de tendencia a 4h con un solo activo genera pocas señales y mucho depende de pocas operaciones.
- Comisiones y mínimo de orden pesan mucho con 10 USDT.
- Fallas operativas (equipo suspendido, red caída, stop no ejecutado) pueden costar más que la estrategia.
