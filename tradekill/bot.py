import argparse, json, logging, os, sys, time
from pathlib import Path

import ccxt
import pandas as pd

from .config import Config
from .data import make_exchange, fetch_ohlcv_df
from .executor import PaperExecutor, ExchangeExecutor, SpotExecutor
from .files import write_json
from .risk import RiskGuard, position_size
from .strategy import add_indicators, decide, explain

log = logging.getLogger("tradekill")
LIVE_PHRASE = "ENTIENDO QUE PUEDO PERDER DINERO"
KEEP = 500  # máximo de eventos y de operaciones que se guardan en el estado


def load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def main():
    load_env()  # antes de leer argumentos: TK_MODE puede venir de .env
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default=os.getenv("TK_MODE", "paper"), choices=["paper", "testnet", "live"])
    ap.add_argument("--poll", type=int, default=int(os.getenv("TK_POLL", "30")), help="segundos entre revisiones")
    a = ap.parse_args()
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
    st = load_state(state_f)
    guard = setup(c, mode, ex, st, state_f)
    log.info("Bot iniciado en modo %s (velas de %s)", mode, c.timeframe)
    if guard.halted:
        log.error("%s. No se abrirán posiciones; se siguen vigilando los stops.", guard.reason)
    while True:
        ctl = read_control()
        if ctl.get("running", True) is False:
            heartbeat(mode, c, running=False, error=None)
            time.sleep(min(a.poll, 5))
            continue
        step(c, mode, ex, data_ex, st, guard, state_f)
        time.sleep(a.poll)


def load_state(state_f):
    st = json.loads(state_f.read_text(encoding="utf-8")) if state_f.exists() else {}
    st.setdefault("pos", {})
    st.setdefault("last", {})
    return st


def setup(c, mode, ex, st, state_f):
    """Enlaza el estado guardado con el ejecutor y devuelve el RiskGuard."""
    ex.pos = st["pos"]  # el mismo diccionario: lo que cambia el ejecutor es lo que se guarda
    guard = RiskGuard(c)
    guard.load(st.get("guard"))
    if mode == "paper":
        ex.cash = st.get("cash", ex.cash)
        return guard
    ex.stops = st.setdefault("stops", {})
    ex.save = lambda: save_state(state_f, mode, ex, st, guard)
    if c.market == "futures":
        ignored = {ex.norm(s) for s in st.get("ignore", [])}
        managed = {ex.norm(s) for s in st["pos"]}
        for s in ex.exchange_positions():
            if s not in managed:
                log.error("Hay posición en %s que el bot no gestiona. Se ignora ese símbolo por seguridad.", s)
                ignored.add(s)
        st["ignore"] = [s for s in c.symbols if ex.norm(s) in ignored]
    for s in c.symbols:
        if s not in st.get("ignore", []):
            ex.prepare(s)
    return guard


def save_state(state_f, mode, ex, st, guard):
    st["pos"] = ex.pos
    if mode == "paper":
        st["cash"] = ex.cash
    if guard.peak is not None:
        st["guard"] = guard.to_dict()
    write_json(state_f, st)


def step(c, mode, ex, data_ex, st, guard, state_f):
    """Una vuelta del bucle: ciclo, guardado y latido."""
    def save():
        save_state(state_f, mode, ex, st, guard)
    try:
        cycle(c, mode, ex, data_ex, st, guard, save)
        st["cycles"] = st.get("cycles", 0) + 1
        save()
        naked = [s for s in ex.pos if s not in ex.stops] if mode != "paper" else []
        heartbeat(mode, c, running=True, error=f"SIN STOP en el exchange: {', '.join(naked)}" if naked else None,
                  ok=not naked, cycles=st["cycles"])
    except Exception as e:
        log.exception("error en ciclo: %s", e)
        try:
            save()
        except Exception:
            log.exception("no se pudo guardar el estado")
        heartbeat(mode, c, running=True, error=f"{type(e).__name__}: {e}"[:300], cycles=st.get("cycles", 0))


def heartbeat(mode, c, running, error, ok=False, cycles=None):
    """Latido: deja constancia de que el bot vive, aunque falle o esté detenido."""
    d = {"mode": mode, "market": c.market, "running": running, "last_error": error,
         "heartbeat": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if cycles is not None:
        d["cycles"] = cycles
    if ok:
        d["last_ok"] = d["heartbeat"]
    update_status(d)


def update_status(new):
    f = Path("state") / "status.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:
        d = {}
    d.update(new)
    write_json(f, d)


def read_control():
    f = Path("state") / "control.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_status(c, mode, eq, start_eq, guard, prices, positions, ctl, events, history, diag=None):
    update_status({
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "mode": mode, "market": c.market,
        "equity": eq, "start_equity": start_eq, "peak": guard.peak, "day_start": guard.day_start, "halted": guard.halted,
        "halt_reason": guard.reason, "paused": bool(ctl.get("paused")), "prices": prices,
        "positions": positions, "limits": {"risk_per_trade": c.risk_per_trade, "max_drawdown": c.max_drawdown,
        "daily_loss_limit": c.daily_loss_limit, "max_leverage": c.max_leverage},
        "diagnostics": diag or {}, "events": events[-50:], "history": history[-50:]})


def add_event(st, text):
    events = st.setdefault("events", [])
    events.append(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}")
    del events[:-KEEP]


def record_close(c, st, sym, pos, exit_px, why):
    """Anota la operación cerrada en el historial y en los eventos."""
    exit_px = float(exit_px or pos["stop"])
    sign = 1 if pos["side"] == "long" else -1
    pnl = (exit_px - pos["entry"]) * pos["qty"] * sign - c.fee * pos["qty"] * (pos["entry"] + exit_px)
    history = st.setdefault("history", [])
    history.append(dict(symbol=sym, side=pos["side"], qty=pos["qty"], entry=pos["entry"], exit=exit_px,
                        pnl=round(pnl, 8), why=why, opened=pos.get("opened"),
                        closed=time.strftime("%Y-%m-%d %H:%M:%S")))
    del history[:-KEEP]
    log.info("CERRAR %s: %s salida=%.2f pnl=%.2f", sym, why, exit_px, pnl)
    add_event(st, f"CERRAR {sym}: {why} salida={exit_px:.2f} pnl={pnl:+.2f}")


def close_position(c, mode, ex, st, sym, price, why):
    pos = ex.pos[sym]
    if mode == "paper":
        px = ex.close(sym, price, why)
    else:
        px = ex.close(sym, pos) or price
        ex.pos.pop(sym, None)
    record_close(c, st, sym, pos, px, why)


def fetch_minutes(data_ex, sym, since):
    """Velas de 1m desde 'since' (ms) hasta ahora, en bloques de 1000."""
    frames = []
    while True:
        df = fetch_ohlcv_df(data_ex, sym, "1m", 1000, since)
        frames.append(df)
        if len(df) < 1000:
            break
        since = int(df.index[-1].timestamp() * 1000) + 60_000
    return pd.concat(frames) if len(frames) > 1 else frames[0]


def check_stop(c, mode, ex, data_ex, st, sym, price):
    """Revisa el stop de una posición abierta, antes de calcular el capital y decidir."""
    pos = ex.pos[sym]
    if mode == "paper":
        candles = None
        since = pos.get("checked")
        if since is not None:
            try:
                candles = fetch_minutes(data_ex, sym, since - since % 60_000)
            except Exception as e:
                log.warning("velas de 1m de %s fallaron (%s), solo se revisa el precio actual", sym, e)
        px = ex.check_stops(sym, candles, price)
        if px is not None:
            record_close(c, st, sym, pos, px, "stop")
        return
    state, px = ex.sync_stop(sym, pos)
    if state in ("filled", "sold"):
        ex.pos.pop(sym, None)
        record_close(c, st, sym, pos, px, "stop" if state == "filled" else "sin stop, venta de emergencia")
    elif state == "replaced":
        add_event(st, f"STOP REPUESTO {sym} en {pos['stop']:.2f}")
    elif state == "unprotected":
        add_event(st, f"ALERTA {sym}: posición SIN STOP y no se pudo vender. Revisa Binance")


def try_open(c, mode, ex, st, sym, side, stop, price, eq, prices, ts, save):
    """Abre si la señal es reciente, el stop queda del lado correcto y el tamaño llega al mínimo."""
    delay = time.time() - (ts.timestamp() + ccxt.Exchange.parse_timeframe(c.timeframe))  # ts: apertura de la vela
    if delay > c.max_signal_delay:
        add_event(st, f"SEÑAL IGNORADA {sym}: la vela cerró hace {delay / 60:.0f} min")
        return
    if (side == "long" and stop >= price) or (side == "short" and stop <= price):
        add_event(st, f"SEÑAL DESCARTADA {sym}: el precio {price:.2f} ya cruzó el stop {stop:.2f}")
        return
    other = sum(abs(p["qty"]) * prices.get(k, p["entry"]) for k, p in ex.pos.items())
    qty = position_size(eq, price, stop, c, other)
    if qty <= 0:
        return
    if qty * price < c.min_notional:
        add_event(st, f"SEÑAL BLOQUEADA {sym}: orden de {qty * price:.2f} USDT bajo el mínimo de {c.min_notional}")
        return
    bought = []

    def on_fill(p):  # se guarda nada más comprar, antes de poner el stop
        ex.pos[sym] = p
        bought.append(p)
        add_event(st, f"ABRIR {side} {sym} qty={p['qty']:.5f} stop={stop:.2f}")
        save()

    try:
        p = ex.open(sym, side, qty, price, stop, on_fill)
    except ccxt.NetworkError:
        # No se sabe si la orden entró: no se repite, para no comprar dos veces
        if not bought:
            st["last"][sym] = str(ts)
            add_event(st, f"ALERTA {sym}: compra con resultado incierto, revisa Binance")
        raise
    if p:
        ex.pos[sym] = p
        log.info("ABRIR %s %s qty=%.5f stop=%.2f", side, sym, p["qty"], stop)
    elif bought:  # se compró pero no se pudo poner el stop, y ya se revendió
        ex.pos.pop(sym, None)
        record_close(c, st, sym, bought[0], bought[0].get("exit"), "sin stop, venta de emergencia")


def cycle(c, mode, ex, data_ex, st, guard, save=lambda: None):
    ctl = read_control()
    events = st.setdefault("events", [])
    prices, frames = {}, {}
    for s in dict.fromkeys(list(c.symbols) + list(ex.pos)):
        if s in st.get("ignore", []):
            continue
        df = fetch_ohlcv_df(data_ex, s, c.timeframe, 400)
        frames[s] = df
        try:
            prices[s] = float(data_ex.fetch_ticker(s)["last"])
        except Exception as e:
            log.warning("ticker %s falló (%s), uso cierre de vela", s, e)
            prices[s] = float(df["close"].iloc[-1])
    # Los stops primero: lo que ya se cerró no debe contar en el capital
    for s in frames:
        if s in ex.pos:
            check_stop(c, mode, ex, data_ex, st, s, prices[s])
            save()
    eq = ex.equity(prices)
    was_halted = guard.halted
    can_open = guard.update(eq) and not ctl.get("paused")
    if guard.halted and not was_halted:
        log.error("%s. No se abrirán posiciones; se siguen vigilando los stops.", guard.reason)
        add_event(st, guard.reason)
    st.setdefault("start_equity", eq)
    save()
    if ctl.get("close_all"):
        for s_ in [k for k in ex.pos if k in prices]:
            close_position(c, mode, ex, st, s_, prices[s_], "cierre manual")
            save()
        cur = read_control()  # se relee para no pisar lo que el panel haya cambiado
        cur["close_all"] = False
        write_json(Path("state") / "control.json", cur)
    for s, df in frames.items():
        closed = df.iloc[:-1]  # la última vela aún está abierta
        ts = closed.index[-1]
        if st["last"].get(s) == str(ts):
            continue
        pos = ex.pos.get(s)
        row = add_indicators(closed, c).iloc[-1]
        act, data = decide(row, pos, c)
        diag = explain(row, pos, c)
        diag["candle"] = str(ts)
        st.setdefault("diag", {})[s] = diag
        log.info("VELA %s %s: %s", s, ts, diag["text"])
        if act == "open" and not can_open:
            msg = "pausado" if ctl.get("paused") else "límite de pérdida diaria o kill switch"
            log.warning("Señal de %s ignorada: %s", s, msg)
            add_event(st, f"SEÑAL IGNORADA {s}: {msg}")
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
            try_open(c, mode, ex, st, s, side, stop, prices[s], eq, prices, ts, save)
        elif act == "close" and pos:
            close_position(c, mode, ex, st, s, prices[s], data)
        elif act == "trail" and pos:
            res = ex.move_stop(s, data, pos)
            if res == "kept":
                add_event(st, f"ALERTA {s}: no se pudo subir el stop, sigue en {pos['stop']:.2f}")
            elif res == "unprotected":
                add_event(st, f"ALERTA {s}: posición SIN STOP y no se pudo vender. Revisa Binance")
            elif res == "sold":
                ex.pos.pop(s, None)
                record_close(c, st, s, pos, pos.get("exit"), "sin stop, venta de emergencia")
        st["last"][s] = str(ts)  # solo después de actuar: si algo falla, se reintenta
        save()
    log.info("equity=%.2f peak=%.2f posiciones=%s", eq, guard.peak, list(ex.pos))
    write_status(c, mode, eq, st["start_equity"], guard, prices, ex.pos, ctl, events, st.get("history", []), st.get("diag"))


if __name__ == "__main__":
    main()
