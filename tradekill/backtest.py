import numpy as np
import pandas as pd
from .config import Config
from .strategy import add_indicators, decide
from .risk import position_size


def backtest(df, c: Config, equity0=10_000.0):
    d = add_indicators(df, c)
    eq, pos, trades, curve = equity0, None, [], []
    peak, day, day_start, halted = equity0, None, equity0, False
    for i in range(1, len(d)):
        row, prev = d.iloc[i], d.iloc[i - 1]
        # 1) stop dentro de la vela actual
        if pos:
            hit = (row["low"] <= pos["stop"]) if pos["side"] == "long" else (row["high"] >= pos["stop"])
            if hit:
                px = pos["stop"] * (1 - c.slippage if pos["side"] == "long" else 1 + c.slippage)
                eq += _close(pos, px, c, trades, "stop")
                pos = None
        # 2) decisión con la vela anterior ya cerrada, ejecución al open de la actual
        act, data = decide(prev, pos, c)
        t = row.name
        dday = t.date() if hasattr(t, "date") else i
        if dday != day:
            day, day_start = dday, eq
        peak = max(peak, eq)
        if eq <= peak * (1 - c.max_drawdown):
            halted = True
        ok = (not halted) and eq > day_start * (1 - c.daily_loss_limit)
        if act == "close" and pos:
            px = row["open"] * (1 - c.slippage if pos["side"] == "long" else 1 + c.slippage)
            eq += _close(pos, px, c, trades, data)
            pos = None
        elif act == "trail" and pos:
            pos["stop"] = data
        elif act == "open" and ok and not pos:
            side, stop = data
            px = row["open"] * (1 + c.slippage if side == "long" else 1 - c.slippage)
            if (side == "long" and stop >= px) or (side == "short" and stop <= px):
                pass
            else:
                qty = position_size(eq, px, stop, c)
                if qty > 0 and qty * px >= c.min_notional:
                    eq -= qty * px * c.fee
                    pos = dict(side=side, entry=px, stop=stop, qty=qty)
        m2m = 0.0
        if pos:
            m2m = (row["close"] - pos["entry"]) * pos["qty"] * (1 if pos["side"] == "long" else -1)
        curve.append(eq + m2m)
    return pd.Series(curve, index=d.index[1:]), pd.DataFrame(trades)


def _close(pos, px, c, trades, why):
    s = 1 if pos["side"] == "long" else -1
    pnl = (px - pos["entry"]) * pos["qty"] * s - px * pos["qty"] * c.fee
    trades.append(dict(side=pos["side"], entry=pos["entry"], exit=px, pnl=pnl, why=why))
    return pnl


def stats(curve, trades, bars_per_year=2190):
    r = curve.pct_change().dropna()
    dd = (curve / curve.cummax() - 1).min()
    yrs = len(curve) / bars_per_year
    cagr = (curve.iloc[-1] / curve.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 and curve.iloc[-1] > 0 else float("nan")
    sharpe = r.mean() / r.std() * np.sqrt(bars_per_year) if r.std() > 0 else 0
    out = dict(retorno_total=curve.iloc[-1] / curve.iloc[0] - 1, cagr=cagr, max_drawdown=dd, sharpe=sharpe,
               operaciones=len(trades))
    if len(trades):
        w = trades[trades.pnl > 0]
        l = trades[trades.pnl <= 0]
        out["acierto"] = len(w) / len(trades)
        out["profit_factor"] = w.pnl.sum() / abs(l.pnl.sum()) if len(l) and l.pnl.sum() != 0 else float("inf")
    return out
