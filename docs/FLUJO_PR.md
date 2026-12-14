# Flujo de PR

1. Un agente autor (o Luis) abre un PR desde una rama `claude/...`.
2. El CI (`.github/workflows/ci.yml`) corre pytest, lint, sintaxis del panel, backtest sintético y build de Docker.
3. Un **agente revisor del proyecto TradeKill**, actuando como experto en SQA, revisa cada PR. No usa API key: es una sesión del proyecto suscrita a la actividad de PRs del repositorio.
4. El revisor deja su veredicto como comentario en el PR (aprobado o cambios solicitados). Si pide cambios, el autor corrige y el CI vuelve a correr.
5. Si el CI está en verde y el revisor aprueba, el revisor fusiona con squash.

## Qué revisa el agente SQA
- Que el cambio coincida con la descripción y resuelva la causa raíz.
- Errores lógicos, casos borde y regresiones; que los tests cubran el cambio.
- Límites de riesgo, manejo de órdenes y ausencia de claves o secretos.
- Que el CI esté en verde en el último commit.

## Aprobación manual de Luis
Si el PR toca `tradekill/risk.py`, `tradekill/executor.py`, `tradekill/config.py`, `.env.example` o `.github/`, el revisor **no fusiona**: deja su revisión y espera la aprobación de Luis (ver `.github/CODEOWNERS`).

## Límite de vueltas
Tras 3 rondas de correcciones sin aprobación, el revisor avisa a Luis en vez de seguir.
