# Resultados del estudio (4h, 2022-01-01 a 2031-02-16, 20000 velas)
Comprar y mantener BNB en todo el periodo: x2.74. Capital inicial 10.0 USDT, comision 0.075% por lado, deslizamiento 0.05%.

## 1. Reglas actuales tal cual (riesgo 1%, minimo de orden 5.5 USDT)
- actual: todo: {'final': 10.0, 'cagr': 0.0, 'max_dd': 0.0, 'ops': 0, 'senales': 1110, 'bloqueadas': 1110, 'acierto': 0, 'pf': inf} | 1a mitad: {'final': 10.0, 'cagr': 0.0, 'max_dd': 0.0, 'ops': 0, 'senales': 549, 'bloqueadas': 549, 'acierto': 0, 'pf': inf} | 2a mitad: {'final': 10.0, 'cagr': 0.0, 'max_dd': 0.0, 'ops': 0, 'senales': 567, 'bloqueadas': 567, 'acierto': 0, 'pf': inf}

## 2. Mismo sistema, minimo de orden desactivado (para ver que pasaria sin el bloqueo)
- actual sin minimo: todo: {'final': 9.39, 'cagr': -0.007, 'max_dd': -0.217, 'ops': 256, 'senales': 257, 'bloqueadas': 0, 'acierto': 0.36, 'pf': 1.02} | 1a mitad: {'final': 11.19, 'cagr': 0.025, 'max_dd': -0.143, 'ops': 115, 'senales': 115, 'bloqueadas': 0, 'acierto': 0.37, 'pf': 1.34} | 2a mitad: {'final': 8.38, 'cagr': -0.038, 'max_dd': -0.197, 'ops': 142, 'senales': 143, 'bloqueadas': 0, 'acierto': 0.34, 'pf': 0.77}

## 3. Barrido de parametros con inversion de 95% del capital (sin riesgo por operacion), minimo respetado
Ordenado por CAGR de la 1a mitad (entrenamiento). La 2a mitad es validacion: lo que importa es que se parezcan.
| entrada | salida | EMA | ATR x | 1a: cagr / dd / ops | 2a: cagr / dd / ops |
|---|---|---|---|---|---|
| 55 | 20 | 200 | 3.0 | 0.203 / -0.298 / 74 | -0.065 / -0.435 / 83 |
| 55 | 20 | 100 | 3.0 | 0.191 / -0.367 / 80 | -0.116 / -0.441 / 56 |
| 55 | 20 | 100 | 4.0 | 0.187 / -0.266 / 69 | -0.116 / -0.463 / 31 |
| 55 | 10 | 200 | 3.0 | 0.178 / -0.297 / 79 | -0.114 / -0.436 / 72 |
| 55 | 10 | 100 | 3.0 | 0.169 / -0.358 / 85 | -0.12 / -0.452 / 71 |
| 55 | 10 | 100 | 4.0 | 0.163 / -0.338 / 82 | -0.115 / -0.446 / 56 |
| 55 | 10 | 200 | 4.0 | 0.162 / -0.289 / 76 | -0.119 / -0.458 / 56 |
| 55 | 5 | 200 | 3.0 | 0.151 / -0.227 / 96 | -0.113 / -0.43 / 63 |
| 55 | 5 | 200 | 4.0 | 0.151 / -0.206 / 96 | -0.115 / -0.435 / 88 |
| 20 | 20 | 200 | 3.0 | 0.148 / -0.561 / 107 | -0.119 / -0.446 / 55 |
| 55 | 5 | 100 | 4.0 | 0.146 / -0.227 / 103 | -0.117 / -0.44 / 76 |
| 55 | 5 | 100 | 3.0 | 0.14 / -0.244 / 103 | -0.116 / -0.438 / 62 |

Combinaciones con CAGR positivo en validacion: 0 de 72.

## 4. Reglas actuales con inversion de 95% del capital
- actual, 95% invertido: todo: {'final': 5.71, 'cagr': -0.06, 'max_dd': -0.68, 'ops': 194, 'senales': 455, 'bloqueadas': 261, 'acierto': 0.35, 'pf': 1.01} | 1a mitad: {'final': 15.53, 'cagr': 0.101, 'max_dd': -0.591, 'ops': 115, 'senales': 115, 'bloqueadas': 0, 'acierto': 0.37, 'pf': 1.34} | 2a mitad: {'final': 5.6, 'cagr': -0.119, 'max_dd': -0.447, 'ops': 59, 'senales': 394, 'bloqueadas': 335, 'acierto': 0.31, 'pf': 0.71}