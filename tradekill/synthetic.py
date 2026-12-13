"""Datos sintéticos SOLO para probar que el código funciona. No sirven para evaluar rentabilidad."""
import numpy as np
import pandas as pd


def make_series(n=8000, seed=1, drift=0.00005, vol=0.012):
    rng = np.random.default_rng(seed)
    # régimen que alterna tendencias y rangos
    regime = np.sign(np.sin(np.arange(n) / 600.0)) * drift
    ret = regime + rng.normal(0, vol, n)
    close = 20000 * np.exp(np.cumsum(ret))
    open_ = np.r_[close[0], close[:-1]]
    spread = np.abs(rng.normal(0, vol / 2, n)) * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    idx = pd.date_range("2022-01-01", periods=n, freq="4h", tz="UTC")
    return pd.DataFrame(dict(open=open_, high=high, low=low, close=close, volume=1.0), index=idx)
