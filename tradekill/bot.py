import argparse, json, logging, os, sys, time
from pathlib import Path
from .config import Config
from .data import make_exchange, fetch_ohlcv_df
from .executor import PaperExecutor, ExchangeExecutor, SpotExecutor
from .risk import RiskGuard, position_size
from .strategy import add_indicators, decide, explain

log = logging.getLogger("tradekill")
LIVE_PHRASE = "ENTIENDO QUE PUEDO PERDER DINERO"


def load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default=os.getenv("TK_MODE", "paper"), choices=["paper", "testnet", "live"])
    ap.add_argument("--poll", type=int, default=int(os.getenv("TK_POLL", "30")), help="segundos entre revisiones")
    a = ap.parse_args()
    load_env()
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("logs/tradekill.log")])
    c = Config()
    mode = a.mode
    tf = os.getenv("TK_TIMEFRAME", "").strip()
    if tf:
        if mode == "paper" and tf in ("1m", "5m", "15m", "1h", "4h"):
            c.timeframe = tf
            log.warning("MODO PRUEBA: velas de %s solo en simulación. No es para dinero real.", tf)
        else:
            log.warning("TK_TIMEFRAME ignorado: solo se permite en modo paper. Se usa %s.", c.timeframe)
    if mode == "live" and os.getenv("TK_LIVE_CONFIRM") != LIVE_PHRASE:
        sys.exit("Modo live bloqueado. Falta TK_LIVE_CONFIRM. Prueba primero semanas en paper y testnet.")
    key, sec = os.getenv("BINANCE_API_KEY", ""), os.getenv("BINANCE_API_SECRET", "")
    if mode != "paper" and not (key and sec):
        sys.exit("Faltan BINANCE_API_KEY y BINANCE_API_SECRET en el entorno (.env del servidor).")
    # En paper se usan solo datos públicos reales, sin claves
    data_ex = make_exchange("live" if mode in ("paper", "live") else "testnet", key if mode != "paper" else "", sec if mode != "paper" else "", c.market)
    ex = PaperExecutor(c) if mode == "paper" else (ExchangeExecutor(data_ex, c) if c.market == "futures" else SpotExecutor(data_ex, c))
    state_f = Path("state") / f"{mode}.json"
    state_f.parent.mkdir(exist_ok=True)
    st = json.loads(state_f.read_text()) if state_f.exists() else {"pos": {}, "last": {}}
    if mode == "paper":
        ex.pos = st["pos"]; ex.cash = st.get("cash", ex.cash)
    else:
        if c.market == "futures":
            for s in ex.exchange_positions():
                if s not in st["pos"]:
                    log.error("Hay posición en %s que el bot no gestiona. Se ignora ese símbolo por seguridad.", s)
                    st.setdefault("ignore", []).append(s)
        for s in c.symbols:
            if s not in st.get("ignore", []):
                ex.prepare(s)
    if mode != "paper":
        ex.stops = st.setdefault("stops", {})
    guard = RiskGuard(c, ex.equity({c.symbols[0]: 1.0}) if mode != "paper" else ex.cash)
    log.info("Bot iniciado en modo %s", mode)
    while True:
        ctl = read_control()
        if ctl.get("running", True) is False:
            heartbeat(mode, c, running=False, error=None)
            time.sleep(min(a.poll, 5))
            continue
        try:
            cycle(c, mode, ex, data_ex, st, guard)
            st["cycles"] = st.get("cycles", 0) + 1
            if mode == "paper":
                st["pos"], st["cash"] = ex.pos, ex.cash
            state_f.write_text(json.dumps(st, indent=2))
            heartbeat(mode, c, running=True, error=None, ok=True, cycles=st["cycles"])
        except Exception as e:
            log.exception("error en ciclo: %s", e)
            heartbeat(mode, c, running=True, error=f"{type(e).__name__}: {e}"[:300], cycles=st.get("cycles", 0))
        if guard.halted and not st.get("halt_logged"):
            log.error("%s. No se abrirán operaciones nuevas; las posiciones siguen con su stop. Revisa manualmente.", guard.reason)
            st["halt_logged"] = True
            st.setdefault("events", []).append(f"{time.strftime('%H:%M:%S')} KILL SWITCH: {guard.reason}. Pausado, sin operaciones nuevas")
        time.sleep(a.poll)


def heartbeat(mode, c, running, error, ok=False, cycles=None):
    """Latido: deja constancia de que el bot vive, aunque falle o esté detenido."""
    f = Path("state") / "status.json"
    try:
        d = json.loads(f.read_text()) if f.exists() else {}
    except Exception:
        d = {}
    d.update({"mode": mode, "market": c.market, "running": running, "last_error": error,
              "heartbeat": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    if cycles is not None:
        d["cycles"] = cycles
    if ok:
        d["last_ok"] = d["heartbeat"]
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=2, default=str)); os.replace(tmp, f)


def read_control():
    f = Path("state") / "control.json"
    try:
        return json.loads(f.read_text())
    except Exception:
        return {}


def write_status(c, mode, eq, start_eq, guard, prices, positions, ctl, events, diag=None):
    (Path("state") / "status.json").write_text(json.dumps({
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "mode": mode, "market": c.market,
        "equity": eq, "start_equity": start_eq, "peak": guard.peak, "day_start": guard.day_start, "halted": guard.halted,
        "halt_reason": guard.reason, "paused": bool(ctl.get("paused")), "prices": prices,
        "positions": positions, "limits": {"risk_per_trade": c.risk_per_trade, "max_drawdown": c.max_drawdown,
        "daily_loss_limit": c.daily_loss_limit, "max_leverage": c.max_leverage},
        "diagnostics": diag or {}, "events": events[-50:]}, indent=2, default=str))


def cycle(c, mode, ex, data_ex, st, guard):
    ctl = read_control()
    events = st.setdefault("events", [])
    prices, frames = {}, {}
    for s in c.symbols:
        if s in st.get("ignore", []):
            continue
        df = fetch_ohlcv_df(data_ex, s, c.timeframe, 400)
        frames[s] = df
        try:
            prices[s] = float(data_ex.fetch_ticker(s)["last"])
        except Exception as e:
            log.warning("ticker %s falló (%s), uso cierre de vela", s, e)
            prices[s] = float(df["close"].iloc[-1])
    eq = ex.equity(prices)
    can_open = guard.update(eq) and not ctl.get("paused")
    if ctl.get("close_all"):
        for s_ in list((ex.pos if mode == "paper" else st["pos"]).keys()):
            p_ = (ex.pos if mode == "paper" else st["pos"])[s_]
            ex.close(s_, prices[s_], "manual") if mode == "paper" else ex.close(s_, p_["side"], p_["qty"])
            st["pos"].pop(s_, None) if mode != "paper" else None
            events.append(f"{time.strftime('%H:%M:%S')} CIERRE MANUAL {s_}")
        ctl["close_all"] = False
        tmp = Path("state") / "control.json.tmp"
        tmp.write_text(json.dumps(ctl)); os.replace(tmp, Path("state") / "control.json")
    for s, df in frames.items():
        if mode == "paper":
            last = df.iloc[-1]
            ex.check_stops(s, last["high"], last["low"])
            st["pos"] = ex.pos
        pos = st["pos"].get(s) if mode != "paper" else ex.pos.get(s)
        if mode != "paper" and pos and not ex.has_position(s, pos):
            log.warning("%s: el stop del exchange cerró la posición", s)
            st["pos"].pop(s, None); pos = None
        closed = df.iloc[:-1]  # la última vela aún está abierta
        ts = str(closed.index[-1])
        if st["last"].get(s) == ts:
            continue
        row = add_indicators(closed, c).iloc[-1]
        act, data = decide(row, pos, c)
        diag = explain(row, pos, c)
        diag["candle"] = ts
        st.setdefault("diag", {})[s] = diag
        log.info("VELA %s %s: %s", s, ts, diag["text"])
        if act == "open" and not can_open:
            msg = "pausado" if ctl.get("paused") else "límite de pérdida diaria o kill switch"
            log.warning("Señal de %s ignorada: %s", s, msg)
            events.append(f"{time.strftime('%H:%M:%S')} SEÑAL IGNORADA {s}: {msg}")
        if act == "open" and can_open:
            side, stop = data
            if (side == "long" and stop >= prices[s]) or (side == "short" and stop <= prices[s]):
                log.warning("Señal de %s descartada: el precio actual %.2f ya cruzó el stop %.2f", s, prices[s], stop)
                events.append(f"{time.strftime('%H:%M:%S')} SEÑAL DESCARTADA {s}: precio ya bajo el stop")
                st["last"][s] = ts
                continue
            other = sum(abs(p["qty"]) * prices.get(k, p["entry"]) for k, p in (ex.pos if mode == "paper" else st["pos"]).items())
            qty = position_size(eq, prices[s], stop, c, other)
            if qty > 0:
                p = ex.open(s, side, qty, prices[s], stop)
                if p:
                    if mode != "paper":
                        st["pos"][s] = p
                    log.info("ABRIR %s %s qty=%.5f stop=%.2f", side, s, qty, stop); events.append(f"{time.strftime('%H:%M:%S')} ABRIR {side} {s} qty={qty:.5f} stop={stop:.2f}")
                else:
                    log.warning("%s: la orden no se abrió (posible mínimo de Binance, qty=%.5f ≈ %.2f USDT)", s, qty, qty * prices[s])
                    events.append(f"{time.strftime('%H:%M:%S')} ORDEN NO ABIERTA {s}: monto {qty * prices[s]:.2f} USDT bajo el mínimo")
        elif act == "close" and pos:
            ex.close(s, prices[s], data) if mode == "paper" else ex.close(s, pos["side"], pos["qty"])
            st["pos"].pop(s, None) if mode != "paper" else None
            log.info("CERRAR %s: %s", s, data); events.append(f"{time.strftime('%H:%M:%S')} CERRAR {s}: {data}")
        elif act == "trail" and pos:
            ex.move_stop(s, data) if mode == "paper" else ex.move_stop(s, data, pos["side"], pos["qty"])
            pos["stop"] = data
        st["last"][s] = ts
    positions = ex.pos if mode == "paper" else st["pos"]
    log.info("equity=%.2f peak=%.2f posiciones=%s", eq, guard.peak, list(positions))
    st.setdefault("start_equity", eq)
    write_status(c, mode, eq, st["start_equity"], guard, prices, positions, ctl, events, st.get("diag"))


if __name__ == "__main__":
    main()
