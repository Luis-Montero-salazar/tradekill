"""Pruebas de bot.py y executor.py con un exchange falso, sin red ni claves."""
import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import ccxt
import pandas as pd
import pytest

from tradekill import bot
from tradekill.config import Config
from tradekill.executor import PaperExecutor, SpotExecutor, ExchangeExecutor
from tradekill.risk import RiskGuard
from tradekill.web import server

SYM = "BNB/USDT"
M = 60_000


class FakeExchange:
    def __init__(self, price=120.0, breakout=True, age=0):
        self.price, self.minutes, self.orders, self.fail = price, [], {}, {}
        self.balance = {"USDT": 10_000.0, "BNB": 0.0}
        self.positions = []
        self.set_candles(breakout, age)

    def set_candles(self, breakout, age=0):
        """Velas de 4h: la última está en curso y la anterior cerró hace 'age' segundos."""
        step = 4 * 3600
        first_open = int(time.time() - age) - 300 * step - 1
        rows = [[(first_open + step * i) * 1000, 100, 101, 99, 100, 1] for i in range(300)]
        if breakout:
            rows[-1][2:5] = [121, 99, 120]
        rows.append([rows[-1][0] + step * 1000, 120, 120, 120, 120, 1])
        self.candles = rows

    def fetch_ohlcv(self, sym, tf, since=None, limit=None):
        if tf == "1m":
            return [r for r in self.minutes if r[0] >= since][:limit]
        return self.candles

    def fetch_ticker(self, sym):
        return {"last": self.price}

    def load_markets(self):
        pass

    def market(self, sym):
        return {"symbol": sym if ":" in sym else sym + ":USDT"}

    def amount_to_precision(self, sym, q):
        return f"{q:.5f}"

    def price_to_precision(self, sym, p):
        return f"{p:.2f}"

    def fetch_balance(self):
        return {"total": dict(self.balance)}

    def fetch_positions(self):
        return self.positions

    def create_order(self, sym, type_, side, qty, price=None, params=None):
        if self.fail.get(type_, 0) > 0:
            self.fail[type_] -= 1
            raise ccxt.ExchangeError(f"fallo simulado {type_}")
        oid = str(len(self.orders) + 1)
        o = dict(id=oid, type=type_, side=side, qty=qty, status="open", filled=0.0, average=None)
        if type_ == "market":
            sign = 1 if side == "buy" else -1
            self.balance["BNB"] += sign * qty
            self.balance["USDT"] -= sign * qty * self.price
            o.update(status="closed", filled=qty, average=self.price)
        self.orders[oid] = o
        return o

    def cancel_order(self, oid, sym):
        o = self.orders[oid]
        if o["status"] != "open":
            raise ccxt.OrderNotFound("ya no está abierta")
        o["status"] = "canceled"
        return o

    def fetch_order(self, oid, sym):
        return self.orders[oid]

    def open_stops(self):
        return [o for o in self.orders.values() if o["type"].startswith("STOP") and o["status"] == "open"]


@pytest.fixture(autouse=True)
def in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # state/ se escribe en tmp_path, nunca en el proyecto
    (tmp_path / "state").mkdir()
    for k in ("TK_TIMEFRAME", "TK_PAPER_EQUITY", "TK_MODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(SpotExecutor, "retry_wait", 0)
    return tmp_path


def make(mode, data, c=None):
    c = c or Config()
    ex = PaperExecutor(c) if mode == "paper" else SpotExecutor(data, c)
    f = Path("state") / f"{mode}.json"
    st = bot.load_state(f)
    guard = bot.setup(c, mode, ex, st, f)
    return c, ex, st, guard, f


def run(mode, data, c, ex, st, guard, f):
    bot.step(c, mode, ex, data, st, guard, f)
    return json.loads(f.read_text()), json.loads(Path("state/status.json").read_text())


def opened(mode="testnet"):
    data = FakeExchange()
    args = make(mode, data)
    run(mode, data, *args)
    return data, args


def test_paper_open_saves_state():
    data = FakeExchange()
    saved, status = run("paper", data, *make("paper", data))
    assert SYM in saved["pos"] and saved["cash"] < 10_000 and SYM in saved["last"]
    assert saved["guard"]["peak"] == saved["start_equity"] == 10_000
    assert status["last_error"] is None and status["positions"][SYM]


def test_kill_switch_survives_restart_and_does_not_open():
    data = FakeExchange()
    c, ex, st, guard, f = make("paper", data)
    guard.load(dict(peak=12_000, day="2000-01-01", day_start=10_000, halted=False, reason=""))
    run("paper", data, c, ex, st, guard, f)
    assert guard.halted and not ex.pos
    guard2 = make("paper", data)[3]  # reinicio
    assert guard2.halted and guard2.reason and guard2.peak == 12_000


def test_main_keeps_running_when_halted(monkeypatch):
    data = FakeExchange()
    Path("state/paper.json").write_text(json.dumps(
        {"pos": {}, "last": {}, "guard": dict(peak=20_000, day="2000-01-01", day_start=1, halted=True, reason="KILL")}))
    monkeypatch.setattr(bot, "make_exchange", lambda *a: data)
    monkeypatch.setattr(bot, "load_env", lambda: None)
    monkeypatch.setattr(bot.sys, "argv", ["bot", "--mode", "paper"])
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        if len(sleeps) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(bot.time, "sleep", sleep)
    with pytest.raises(KeyboardInterrupt):
        bot.main()
    status = json.loads(Path("state/status.json").read_text())
    assert status["cycles"] == 3 and status["halted"] and not status["positions"]


def test_daily_limit_is_persisted():
    g = RiskGuard(Config(), 10_000)
    g.update(9_700)
    g2 = RiskGuard(Config())
    g2.load(json.loads(json.dumps(g.to_dict())))
    assert not g2.update(9_700) and g2.day_start == 10_000


@pytest.mark.parametrize("price,age,event", [(120, 3600, "SEÑAL IGNORADA"), (50, 0, "SEÑAL DESCARTADA")],
                         ids=["vela_vieja", "bajo_stop"])
def test_stale_or_crossed_signal_does_not_open(price, age, event):
    data = FakeExchange(price=price, age=age)
    saved, _ = run("paper", data, *make("paper", data))
    assert not saved["pos"] and event in saved["events"][-1] and SYM in saved["last"]


def test_min_notional_in_paper_is_logged():
    data = FakeExchange()
    saved, _ = run("paper", data, *make("paper", data, Config(paper_equity=5)))  # ni con todo el capital llega a 5.5
    assert not saved["pos"] and "BLOQUEADA" in saved["events"][-1]


def paper_position(t0, stop=90.0):
    ex = PaperExecutor(Config())
    ex.clock = lambda: t0
    ex.open(SYM, "long", 1.0, 100.0, stop)
    return ex


def frame(*rows):
    df = pd.DataFrame(list(rows), columns=["ts", "open", "high", "low", "close"])
    df.index = pd.to_datetime(df.pop("ts"), unit="ms", utc=True)
    return df


def test_paper_stop_ignores_lows_before_entry_or_raise():
    t = 1_000 * M
    ex = paper_position(t + 30_000)
    assert ex.check_stops(SYM, frame([t, 100, 101, 80, 100]), 100) is None
    ex.clock = lambda: t + M + 10_000
    ex.move_stop(SYM, 98)
    assert ex.check_stops(SYM, frame([t + M, 99, 101, 95, 100]), 100) is None
    assert SYM in ex.pos


def test_paper_stop_after_gap_fills_at_open():
    t = 1_000 * M
    ex = paper_position(t)
    px = ex.check_stops(SYM, frame([t, 100, 101, 99, 100], [t + 500 * M, 70, 75, 65, 72]), 100)
    assert px == pytest.approx(70 * (1 - ex.c.slippage)) and not ex.pos


def test_paper_stop_intrabar_fills_at_stop_and_is_recorded():
    data, args = opened("paper")
    c, ex = args[0], args[1]
    pos = ex.pos[SYM]
    pos["since"] = pos["checked"] = pos["since"] - 10 * M
    t = pos["since"] - pos["since"] % M + 2 * M
    data.minutes = [[t, 120, 121, 1, 120, 1]]
    saved, status = run("paper", data, *args)
    h = saved["history"][0]
    assert h["why"] == "stop" and h["closed"] and h["exit"] == pytest.approx(pos["stop"] * (1 - c.slippage))
    assert h["pnl"] == pytest.approx(saved["cash"] - 10_000)
    assert "stop" in saved["events"][-1] and status["history"] and not saved["pos"]


def test_old_state_is_compatible():
    old = {"pos": {}, "last": {SYM: "2026-12-13 16:00:00+00:00"}, "events": [], "start_equity": 10000.0,
           "cash": 10000.0, "cycles": 140}
    Path("state/paper.json").write_text(json.dumps(old, indent=2))
    data = FakeExchange(breakout=False)
    saved, _ = run("paper", data, *make("paper", data))
    assert saved["cycles"] == 141 and saved["cash"] == saved["start_equity"] == 10_000


def test_close_all_keeps_other_control_keys():
    data, args = opened("paper")
    Path("state/control.json").write_text(json.dumps({"close_all": True, "running": True, "x": 1}))
    saved, _ = run("paper", data, *args)
    assert not saved["pos"] and saved["history"][-1]["why"] == "cierre manual"
    assert json.loads(Path("state/control.json").read_text()) == {"close_all": False, "running": True, "x": 1}


def test_panel_post_keeps_running():
    Path("state/control.json").write_text(json.dumps({"running": False}))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/api/control", data=b'{"paused": true}', method="POST"), timeout=5)
    finally:
        srv.shutdown()
        srv.server_close()
    assert json.loads(Path("state/control.json").read_text()) == {"running": False, "paused": True}


def test_candle_not_marked_if_order_fails():
    data = FakeExchange()
    args = make("testnet", data)
    data.fail["market"] = 1
    saved, status = run("testnet", data, *args)
    assert SYM not in saved["last"] and status["last_error"]
    saved, _ = run("testnet", data, *args)
    assert SYM in saved["last"] and SYM in saved["pos"]


def test_uncertain_buy_is_not_repeated():
    data = FakeExchange()

    def timeout(*a, **k):
        raise ccxt.RequestTimeout("sin respuesta")

    data.create_order = timeout
    saved, _ = run("testnet", data, *make("testnet", data))
    assert SYM in saved["last"] and "incierto" in saved["events"][-1]


def test_position_saved_before_stop():
    data = FakeExchange()
    args = make("testnet", data)
    seen, create = [], data.create_order

    def spy(sym, type_, *a):
        if type_ == "STOP_LOSS_LIMIT":
            seen.append(json.loads(args[4].read_text())["pos"])
        return create(sym, type_, *a)

    data.create_order = spy
    saved, _ = run("testnet", data, *args)
    assert SYM in seen[0] and saved["stops"][SYM] and len(data.open_stops()) == 1


def test_stop_retry_then_ok():
    data = FakeExchange()
    data.fail["STOP_LOSS_LIMIT"] = 2
    saved, _ = run("testnet", data, *make("testnet", data))
    assert SYM in saved["pos"] and len(data.open_stops()) == 1


def test_stop_impossible_sells():
    data = FakeExchange()
    data.fail["STOP_LOSS_LIMIT"] = 99
    saved, _ = run("testnet", data, *make("testnet", data))
    assert not saved["pos"] and data.balance["BNB"] == pytest.approx(0)
    assert "emergencia" in saved["history"][-1]["why"]


def test_stop_and_sell_impossible_is_reported_and_retried():
    data = FakeExchange()
    args = make("testnet", data)
    data.fail["STOP_LOSS_LIMIT"] = 99
    create = data.create_order

    def no_sell(sym, type_, side, *a):
        if type_ == "market" and side == "sell":
            raise ccxt.ExchangeError("no se puede vender")
        return create(sym, type_, side, *a)

    data.create_order = no_sell
    saved, status = run("testnet", data, *args)
    assert SYM in saved["pos"] and "SIN STOP" in status["last_error"]
    data.fail.clear()
    saved, status = run("testnet", data, *args)
    assert len(data.open_stops()) == 1 and status["last_error"] is None


@pytest.mark.parametrize("state", ["canceled", "expired"])
def test_canceled_stop_is_replaced(state):
    data, args = opened()
    data.open_stops()[0]["status"] = state
    saved, _ = run("testnet", data, *args)
    assert SYM in saved["pos"] and len(data.open_stops()) == 1 and "REPUESTO" in saved["events"][-1]


def test_filled_stop_closes_position():
    data, args = opened()
    o = data.open_stops()[0]
    o.update(status="closed", filled=o["qty"], average=100.0)
    data.balance["BNB"] = 0.0
    saved, _ = run("testnet", data, *args)
    assert not saved["pos"] and not saved["stops"] and saved["history"][-1]["exit"] == 100.0


def test_move_stop_failure_keeps_old_stop():
    data, (c, ex, st, guard, f) = opened()
    pos = ex.pos[SYM]
    old = pos["stop"]
    data.fail["STOP_LOSS_LIMIT"] = 3
    assert ex.move_stop(SYM, old + 1, pos) == "kept"
    assert pos["stop"] == old and len(data.open_stops()) == 1
    assert ex.move_stop(SYM, old + 1, pos) == "moved" and len(data.open_stops()) == 1


def test_move_stop_when_already_filled():
    data, (c, ex, st, guard, f) = opened()
    o = data.open_stops()[0]
    o.update(status="closed", filled=o["qty"])
    assert ex.move_stop(SYM, ex.pos[SYM]["stop"] + 1, ex.pos[SYM]) == "filled"
    assert ex.stops[SYM] == o["id"]


def test_failed_sell_restores_stop():
    data, (c, ex, st, guard, f) = opened()
    data.fail["market"] = 1
    with pytest.raises(ccxt.ExchangeError):
        ex.close(SYM, ex.pos[SYM])
    assert len(data.open_stops()) == 1


def test_spot_equity_counts_only_managed_coins():
    data = FakeExchange()
    data.balance["BNB"] = 50.0  # BNB del usuario, no del bot
    ex = make("testnet", data)[1]
    assert ex.equity({SYM: 120.0}) == 10_000
    ex.pos[SYM] = dict(qty=2.0, entry=100.0)
    assert ex.equity({SYM: 120.0}) == 10_240


def test_futures_symbols_are_normalized():
    data = FakeExchange()
    data.positions = [{"symbol": "BNB/USDT:USDT", "contracts": 1}]
    data.set_margin_mode = data.set_leverage = lambda *a: None
    c = Config(market="futures")
    ex = ExchangeExecutor(data, c)
    assert ex.has_position(SYM)
    f = Path("state/testnet.json")
    st = bot.load_state(f)
    bot.setup(c, "testnet", ex, st, f)
    assert st["ignore"] == [SYM]
    st = {"pos": {SYM: {}}, "last": {}}
    bot.setup(c, "testnet", ex, st, f)
    assert st["ignore"] == []


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("TK_TIMEFRAME", "5m")
    monkeypatch.setenv("TK_PAPER_EQUITY", "500")
    c = Config()
    assert c.timeframe == "4h" and PaperExecutor(c).cash == 500 and c.fee == 0.001
    assert Config(market="futures").fee == 0.0005
