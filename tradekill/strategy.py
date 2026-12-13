"""Lógica de decisión compartida entre backtest, paper y real.
Una sola función decide(): así lo que se prueba es exactamente lo que se ejecuta."""
import numpy as np
import pandas as pd


def add_indicators(df: pd.DataFrame, c) -> pd.DataFrame:
    d = df.copy()
    pc = d["close"].shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - pc).abs(), (d["low"] - pc).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / c.atr_period, adjust=False).mean()
    d["ema"] = d["close"].ewm(span=c.ema_trend, adjust=False).mean()
    # canales con shift(1): solo usan velas ANTERIORES, sin mirar el futuro
    d["hh"] = d["high"].rolling(c.entry_lookback).max().shift(1)
    d["ll"] = d["low"].rolling(c.entry_lookback).min().shift(1)
    d["exit_hh"] = d["high"].rolling(c.exit_lookback).max().shift(1)
    d["exit_ll"] = d["low"].rolling(c.exit_lookback).min().shift(1)
    return d


def decide(row, pos, c):
    """row: última vela CERRADA con indicadores. pos: None o dict(side, entry, stop).
    Devuelve (accion, dato): ('open', (side, stop)), ('close', motivo), ('trail', nuevo_stop) o (None, None)."""
    if any(pd.isna(row[k]) for k in ("atr", "ema", "hh", "ll", "exit_hh", "exit_ll")):
        return None, None
    close, atr = row["close"], row["atr"]
    if pos is None:
        if close > row["hh"] and close > row["ema"]:
            return "open", ("long", close - c.atr_stop_mult * atr)
        if c.shorts_enabled() and close < row["ll"] and close < row["ema"]:
            return "open", ("short", close + c.atr_stop_mult * atr)
        return None, None
    if pos["side"] == "long":
        if close < row["exit_ll"]:
            return "close", "salida por canal"
        new = close - c.atr_stop_mult * atr
        if new > pos["stop"]:
            return "trail", new
    else:
        if close > row["exit_hh"]:
            return "close", "salida por canal"
        new = close + c.atr_stop_mult * atr
        if new < pos["stop"]:
            return "trail", new
    return None, None
