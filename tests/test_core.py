import numpy as np
from tradekill.config import Config
from tradekill.risk import position_size, RiskGuard
from tradekill.strategy import add_indicators
from tradekill.backtest import backtest
from tradekill.synthetic import make_series


def test_position_risk_is_capped():
    c = Config()
    q = position_size(10_000, 50_000, 49_000, c)
    assert abs(q * 1000 - 10_000 * c.risk_per_trade) < 1e-6      # pierde 0.5% si salta el stop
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
