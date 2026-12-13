import time
import pandas as pd
import ccxt


def make_exchange(mode, key="", secret="", market="spot"):
    cls = ccxt.binanceusdm if market == "futures" else ccxt.binance
    ex = cls({"apiKey": key, "secret": secret, "enableRateLimit": True})
    if mode == "testnet":
        ex.set_sandbox_mode(True)
    return ex


def fetch_ohlcv_df(ex, symbol, timeframe, limit=600, since=None):
    rows = ex.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df.index = pd.to_datetime(df.pop("ts"), unit="ms", utc=True)
    return df


def download_history(ex, symbol, timeframe, years=4):
    ms = ex.parse_timeframe(timeframe) * 1000
    since = ex.milliseconds() - int(years * 365 * 86400 * 1000)
    frames = []
    while since < ex.milliseconds():
        df = fetch_ohlcv_df(ex, symbol, timeframe, 1000, since)
        if df.empty:
            break
        frames.append(df)
        since = int(df.index[-1].timestamp() * 1000) + ms
        time.sleep(0.2)
    return pd.concat(frames).loc[lambda x: ~x.index.duplicated()]
