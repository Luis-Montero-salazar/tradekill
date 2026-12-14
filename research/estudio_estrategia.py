"""Estudio de estrategia para TradeKill (spot, BNB/USDT, solo long, solo simulacion).

Uso:
  python research/estudio_estrategia.py --years 6            (descarga de Binance y guarda CSV en research/data)
  python research/estudio_estrategia.py --synthetic          (solo para probar que el script corre)

Diferencias con backtest.py del bot, a proposito:
  1) Respeta el minimo de orden de Binance (min_notional) y cuenta cuantas senales se bloquean.
  2) Usa comisiones de spot: 0.10% por lado (0.075% si se paga con BNB) mas deslizamiento.
  3) Capital inicial de 10 USDT, como en la realidad.
  4) Separa datos en dos mitades (entrenamiento y validacion) para no engañarse.
"""
import argparse, itertools, sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tradekill.config import Config
from tradekill.strategy import add_indicators, decide

EQ0 = 10.0


def sim(df, c, sizing="risk", frac=0.95, fee=0.00075, slip=0.0005, min_notional=5.5):
    """sizing 'risk': usa position_size actual (riesgo por operacion). 'frac': invierte frac del capital."""
    d = add_indicators(df, c)
    eq, pos, trades, curve = EQ0, None, [], []
    peak, blocked, signals = EQ0, 0, 0
    for i in range(1, len(d)):
        row, prev = d.iloc[i], d.iloc[i - 1]
        if pos and row["low"] <= pos["stop"]:
            px = min(pos["stop"], row["open"]) * (1 - slip)
            eq += (px - pos["entry"]) * pos["qty"] - px * pos["qty"] * fee
            trades.append(((px / pos["entry"]) - 1, "stop"))
            pos = None
        act, data = decide(prev, pos, c)
        halted = eq <= peak * (1 - c.max_drawdown) and False  # el kill switch se evalua aparte
        if act == "close" and pos:
            px = row["open"] * (1 - slip)
            eq += (px - pos["entry"]) * pos["qty"] - px * pos["qty"] * fee
            trades.append(((px / pos["entry"]) - 1, "canal"))
            pos = None
        elif act == "trail" and pos:
            pos["stop"] = data
        elif act == "open" and not pos and not halted:
            signals += 1
            _, stop = data
            px = row["open"] * (1 + slip)
            if stop < px:
                qty = min(eq * c.risk_per_trade / (px - stop), eq / px) if sizing == "risk" else eq * frac / px
                if qty * px < min_notional:
                    blocked += 1
                else:
                    eq -= qty * px * fee
                    pos = dict(side="long", entry=px, stop=stop, qty=qty)
        peak = max(peak, eq)
        curve.append(eq + ((row["close"] - pos["entry"]) * pos["qty"] if pos else 0.0))
    curve = pd.Series(curve, index=d.index[1:])
    return curve, trades, signals, blocked


def resumen(curve, trades, signals, blocked, bars_per_year):
    yrs = len(curve) / bars_per_year
    fin = curve.iloc[-1]
    cagr = (fin / EQ0) ** (1 / yrs) - 1 if fin > 0 and yrs > 0 else float("nan")
    dd = (curve / curve.cummax() - 1).min()
    r = np.array([t[0] for t in trades]) if trades else np.array([])
    gan, per = r[r > 0].sum(), -r[r <= 0].sum()
    return dict(final=round(float(fin), 2), cagr=round(float(cagr), 3), max_dd=round(float(dd), 3), ops=len(trades),
                senales=signals, bloqueadas=blocked, acierto=round(float((r > 0).mean()), 2) if len(r) else 0,
                pf=round(float(gan / per), 2) if per > 0 else float("inf"))


def cargar(a):
    if a.synthetic:
        from tradekill.synthetic import make_series
        return make_series(n=20000, seed=3)
    f = Path(__file__).parent / "data" / f"BNBUSDT_{a.tf}.csv"
    if f.exists() and not a.refresh:
        return pd.read_csv(f, index_col=0, parse_dates=True)
    from tradekill.data import make_exchange, download_history
    df = download_history(make_exchange("live"), "BNB/USDT", a.tf, a.years)
    f.parent.mkdir(exist_ok=True)
    df.to_csv(f)
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--years", type=float, default=6)
    ap.add_argument("--tf", default="4h")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--out", default=str(Path(__file__).parent / "resultados.md"))
    a = ap.parse_args()
    df = cargar(a)
    bpy = {"1h": 8760, "4h": 2190, "1d": 365}[a.tf]
    mid = df.index[len(df) // 2]
    L = []
    P = lambda s="": (print(s), L.append(s))
    P(f"# Resultados del estudio ({a.tf}, {df.index[0].date()} a {df.index[-1].date()}, {len(df)} velas)")
    bh = df["close"].iloc[-1] / df["close"].iloc[0]
    P(f"Comprar y mantener BNB en todo el periodo: x{bh:.2f}. Capital inicial {EQ0} USDT, comision 0.075% por lado, deslizamiento 0.05%.\n")

    def run(c, label, **kw):
        out = {}
        for nombre, sub in (("todo", df), ("1a mitad", df[df.index < mid]), ("2a mitad", df[df.index >= mid])):
            out[nombre] = resumen(*sim(sub, c, **kw), bars_per_year=bpy)
        P(f"- {label}: " + " | ".join(f"{k}: {v}" for k, v in out.items()))

    P("## 1. Reglas actuales tal cual (riesgo 1%, minimo de orden 5.5 USDT)")
    run(Config(timeframe=a.tf), "actual")
    P("\n## 2. Mismo sistema, minimo de orden desactivado (para ver que pasaria sin el bloqueo)")
    run(Config(timeframe=a.tf), "actual sin minimo", min_notional=0)
    P("\n## 3. Barrido de parametros con inversion de 95% del capital (sin riesgo por operacion), minimo respetado")
    rows = []
    for ent, ext, ema, mult in itertools.product([10, 20, 30, 55], [5, 10, 20], [100, 200], [2.0, 3.0, 4.0]):
        c = Config(timeframe=a.tf, entry_lookback=ent, exit_lookback=ext, ema_trend=ema, atr_stop_mult=mult)
        r1 = resumen(*sim(df[df.index < mid], c, sizing="frac"), bars_per_year=bpy)
        r2 = resumen(*sim(df[df.index >= mid], c, sizing="frac"), bars_per_year=bpy)
        rows.append((ent, ext, ema, mult, r1, r2))
    rows.sort(key=lambda x: -(x[4]["cagr"] if x[4]["cagr"] == x[4]["cagr"] else -9))
    P("Ordenado por CAGR de la 1a mitad (entrenamiento). La 2a mitad es validacion: lo que importa es que se parezcan.")
    P("| entrada | salida | EMA | ATR x | 1a: cagr / dd / ops | 2a: cagr / dd / ops |")
    P("|---|---|---|---|---|---|")
    for ent, ext, ema, mult, r1, r2 in rows[:12]:
        P(f"| {ent} | {ext} | {ema} | {mult} | {r1['cagr']} / {r1['max_dd']} / {r1['ops']} | {r2['cagr']} / {r2['max_dd']} / {r2['ops']} |")
    pos2 = sum(1 for r in rows if r[5]["cagr"] == r[5]["cagr"] and r[5]["cagr"] > 0)
    P(f"\nCombinaciones con CAGR positivo en validacion: {pos2} de {len(rows)}.")
    P("\n## 4. Reglas actuales con inversion de 95% del capital")
    run(Config(timeframe=a.tf), "actual, 95% invertido", sizing="frac")
    Path(a.out).write_text("\n".join(L), encoding="utf-8")
    print("\nGuardado en", a.out)
