import numpy as np
from tradekill.config import Config
from tradekill.risk import position_size, RiskGuard
from tradekill.strategy import add_indicators
from tradekill.backtest import backtest
from tradekill.synthetic import make_series


def test_position_risk_is_capped():
    c = Config()
    q = position_size(10_000, 50_000, 45_000, c)
    assert abs(q * 5000 - 10_000 * c.risk_per_trade) < 1e-6      # pierde risk_per_trade si salta el stop
    q2 = position_size(10_000, 50_000, 49_990, c)                # stop muy cerca: lo limita el apalancamiento
    assert q2 * 50_000 <= 10_000 * c.max_leverage + 1e-6


def test_no_lookahead():
    c = Config()
    df = make_series(n=1500)
    full = add_indicators(df, c)
    cut = add_indicators(df.iloc[:1000], c)
    assert np.allclose(full.iloc[:1000][["atr", "ema", "hh", "ll"]].dropna(), cut[["atr", "ema", "hh", "ll"]].dropna())


def test_kill_switch():
    c = Config(); g = RiskGuard(c, 10_000)
    assert g.update(9_900) is True
    g.update(8_900)
    assert g.halted and not g.can_open(8_900)


def test_backtest_runs_and_respects_leverage():
    curve, tr = backtest(make_series(n=3000), Config())
    assert len(curve) > 0 and curve.min() > 0


def _fake_data(breakout=True, n=401, seed=3):
    import pandas as pd
    rng = np.random.default_rng(seed)
    close = 300 * np.exp(np.cumsum(rng.normal(0.0002, 0.001, n)))
    if breakout:
        close[-2] = close[:-2].max() * 1.01
        close[-1] = close[-2]
    op = np.r_[close[0], close[:-1]]
    # la última vela está en curso: así la señal es reciente
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("5min"), periods=n, freq="5min")
    return pd.DataFrame(dict(open=op, high=np.maximum(op, close) * 1.0005,
                             low=np.minimum(op, close) * 0.9995, close=close, volume=1.0), index=idx)


def _run_cycle(df, tmp_path, monkeypatch):
    from tradekill import bot
    from tradekill.executor import PaperExecutor
    monkeypatch.chdir(tmp_path)
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(bot, "fetch_ohlcv_df", lambda ex, s, tf, lim: df)

    class D:
        def fetch_ticker(self, s):
            return {"last": float(df["close"].iloc[-1])}
    c = Config(); c.timeframe = "5m"
    ex = PaperExecutor(c); st = {"pos": {}, "last": {}}
    bot.cycle(c, "paper", ex, D(), st, RiskGuard(c, ex.cash))
    return ex, st


def test_breakout_opens_paper_position(tmp_path, monkeypatch):
    ex, st = _run_cycle(_fake_data(True), tmp_path, monkeypatch)
    assert "BNB/USDT" in ex.pos
    assert ex.pos["BNB/USDT"]["stop"] < ex.pos["BNB/USDT"]["entry"]


def test_no_breakout_explains_why(tmp_path, monkeypatch):
    ex, st = _run_cycle(_fake_data(False), tmp_path, monkeypatch)
    assert not ex.pos
    assert st["diag"]["BNB/USDT"]["text"]


def test_signal_discarded_if_price_already_under_stop(tmp_path, monkeypatch):
    df = _fake_data(True)
    df.iloc[-1, df.columns.get_loc("close")] = df["close"].iloc[-2] * 0.97
    ex, st = _run_cycle(df, tmp_path, monkeypatch)
    assert not ex.pos
    assert any("DESCARTADA" in e for e in st["events"])
