"""Uso:
  python run_backtest.py --synthetic            (solo prueba de que funciona)
  python run_backtest.py --years 4              (datos reales de Binance, requiere internet)
  python run_backtest.py --csv ruta.csv         (CSV con ts,open,high,low,close,volume)"""
import argparse
import pandas as pd
from tradekill.config import Config
from tradekill.backtest import backtest, stats

ap = argparse.ArgumentParser()
ap.add_argument("--synthetic", action="store_true")
ap.add_argument("--csv")
ap.add_argument("--years", type=float, default=4)
a = ap.parse_args()
c = Config()
sets = {}
if a.synthetic:
    from tradekill.synthetic import make_series
    sets = {"SINTETICO-1": make_series(seed=1), "SINTETICO-2": make_series(seed=2)}
elif a.csv:
    d = pd.read_csv(a.csv, index_col=0, parse_dates=True)
    sets = {a.csv: d}
else:
    from tradekill.data import make_exchange, download_history
    ex = make_exchange("live")
    sets = {s: download_history(ex, s, c.timeframe, a.years) for s in c.symbols}
for name, df in sets.items():
    curve, tr = backtest(df, c)
    print(name, {k: round(float(v), 3) for k, v in stats(curve, tr).items()})
