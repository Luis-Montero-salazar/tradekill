import logging
import time

import ccxt

log = logging.getLogger("tradekill")
MINUTE_MS = 60_000


def now_ms():
    return int(time.time() * 1000)


def now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


class PaperExecutor:
    """Simula fills con precios reales de mercado, sin tocar dinero."""

    def __init__(self, c, equity=None):
        self.c, self.cash, self.pos = c, c.paper_equity if equity is None else equity, {}
        self.clock = now_ms

    def equity(self, prices):
        e = self.cash
        for s, p in self.pos.items():
            e += (prices.get(s, p["entry"]) - p["entry"]) * p["qty"] * (1 if p["side"] == "long" else -1)
        return e

    def open(self, sym, side, qty, price, stop, on_fill=None):
        if qty * price < self.c.min_notional:
            return None
        px = price * (1 + self.c.slippage if side == "long" else 1 - self.c.slippage)
        self.cash -= qty * px * self.c.fee
        t = self.clock()
        self.pos[sym] = dict(side=side, entry=px, stop=stop, qty=qty, since=t, checked=t, opened=now_text())
        if on_fill:
            on_fill(self.pos[sym])
        return self.pos[sym]

    def close(self, sym, price, why=""):
        """Cierra y devuelve el precio de salida."""
        p = self.pos.pop(sym)
        s = 1 if p["side"] == "long" else -1
        px = price * (1 - self.c.slippage if s == 1 else 1 + self.c.slippage)
        pnl = (px - p["entry"]) * p["qty"] * s - px * p["qty"] * self.c.fee
        self.cash += pnl
        log.info("PAPER cierre %s %s pnl=%.2f (%s)", sym, p["side"], pnl, why)
        return px

    def move_stop(self, sym, stop, pos=None):
        p = self.pos[sym]
        p["stop"], p["since"] = stop, self.clock()  # el stop nuevo no vale para precios anteriores
        return "moved"

    def has_position(self, sym, pos=None):
        return sym in self.pos

    def check_stops(self, sym, candles, price):
        """candles: velas de 1m desde la última revisión (None si no se pudieron descargar).
        Solo cuentan las que empiezan después de la entrada o de la última subida del stop; el minuto
        en que eso ocurrió se cubre con el precio actual. Devuelve el precio de salida o None."""
        p = self.pos.get(sym)
        if not p:
            return None
        t0 = self.clock()
        since = p.setdefault("since", t0)  # posiciones guardadas sin marca de tiempo
        checked = p.setdefault("checked", t0)
        long, stop, fill, last = p["side"] == "long", p["stop"], None, checked
        if candles is not None:
            for ts, k in candles.iterrows():
                t = int(ts.timestamp() * 1000)
                if t < since or t < checked - checked % MINUTE_MS:
                    continue
                last = max(last, t)
                if (k["low"] <= stop) if long else (k["high"] >= stop):
                    # si hubo salto (abrió ya más allá del stop) se llena en la apertura
                    fill = min(stop, k["open"]) if long else max(stop, k["open"])
                    break
        if fill is None and ((price <= stop) if long else (price >= stop)):
            fill = price
        if fill is None:
            p["checked"] = last  # la vela en curso se vuelve a revisar la próxima vez
            return None
        return self.close(sym, float(fill), "stop")


class _LiveExecutor:
    """Lo común a los ejecutores reales: que ninguna posición quede sin stop sin que se sepa."""

    retries, retry_wait = 3, 1.0

    def __init__(self, ex, c):
        self.ex, self.c, self.stops, self.pos = ex, c, {}, {}
        self.save = lambda: None  # el bot lo sustituye para guardar el estado
        self.ex.load_markets()

    def _saved(self):
        try:
            self.save()
        except Exception as e:  # un fallo de disco no debe dejar la posición sin stop
            log.exception("no se pudo guardar el estado: %s", e)

    def _protect(self, sym, side, qty, stop):
        """Pone el stop, con reintentos. Devuelve True si quedó puesto."""
        for i in range(self.retries):
            try:
                self.stops[sym] = self._place_stop(sym, side, qty, stop)
            except Exception as e:
                log.error("%s: fallo al poner el stop (intento %d de %d): %s", sym, i + 1, self.retries, e)
                time.sleep(self.retry_wait)
                continue
            self._saved()
            return True
        return False

    def _emergency_close(self, sym, side, qty):
        """Sin stop posible: se vende a mercado. Devuelve ("sold", precio) o ("unprotected", None)."""
        try:
            o = self._market_close(sym, side, qty)
        except Exception as e:
            log.critical("%s: SIN STOP y la venta de emergencia falló (%s). Revisa Binance YA.", sym, e)
            return "unprotected", None
        log.error("%s: no se pudo poner el stop; posición cerrada a mercado", sym)
        return "sold", o.get("average")

    def _cancel_stop(self, sym):
        """Devuelve ("canceled" | "filled", cantidad ejecutada). Si no se puede confirmar,
        conserva el id del stop y lanza el error."""
        oid = self.stops.get(sym)
        if not oid:
            return "canceled", 0.0
        try:
            o = self.ex.cancel_order(oid, sym) or {}
        except Exception as e:
            try:
                o = self.ex.fetch_order(oid, sym)
            except ccxt.OrderNotFound:
                o = {"status": "canceled"}
            if o.get("status") == "closed" and float(o.get("filled") or 0) > 0:
                return "filled", float(o["filled"])
            if o.get("status") not in ("canceled", "expired"):
                log.warning("no se pudo cancelar stop %s: %s", oid, e)
                raise e
        self.stops.pop(sym, None)
        return "canceled", float(o.get("filled") or 0)

    def open(self, sym, side, qty, price, stop, on_fill=None):
        """on_fill(pos) se llama justo tras la compra, antes de poner el stop. Si el stop falla
        y se revende, devuelve None y deja en pos["exit"] el precio de salida."""
        pos = self._enter(sym, side, qty, price, stop)
        if not pos:
            return None
        if on_fill:
            try:
                on_fill(pos)
            except Exception as e:
                log.exception("no se pudo guardar la posición: %s", e)
        if self._protect(sym, side, pos["qty"], stop):
            return pos
        state, px = self._emergency_close(sym, side, pos["qty"])
        if state == "sold":
            pos["exit"] = px or pos["entry"]
            return None
        return pos  # sigue abierta: se reintentará el stop en el próximo ciclo

    def move_stop(self, sym, stop, pos):
        """Devuelve "moved", "kept" (sigue el stop anterior), "filled" (ya había saltado),
        "sold" (se cerró a mercado) o "unprotected"."""
        if self._cancel_stop(sym)[0] == "filled":
            return "filled"  # el próximo ciclo lo registra
        old = pos["stop"]
        if self._protect(sym, pos["side"], pos["qty"], stop):
            pos["stop"] = stop
            return "moved"
        if self._protect(sym, pos["side"], pos["qty"], old):
            return "kept"
        state, px = self._emergency_close(sym, pos["side"], pos["qty"])
        if state == "sold":
            pos["exit"] = px or old
        return state

    def close(self, sym, pos):
        """Cierra a mercado y devuelve el precio de salida."""
        state, done = self._cancel_stop(sym)
        if state == "filled":
            self.stops.pop(sym, None)
            return pos["stop"]
        qty = pos["qty"] - done
        try:
            o = self._market_close(sym, pos["side"], qty)
        except Exception:
            if not self._protect(sym, pos["side"], qty, pos["stop"]):
                log.critical("%s: la venta falló y no se pudo reponer el stop. Revisa Binance YA.", sym)
            raise
        return o.get("average")


class ExchangeExecutor(_LiveExecutor):
    """Binance USDT-M Futures vía ccxt (testnet o real). Cada posición lleva un stop en el exchange,
    así que protege la cuenta aunque el bot o el servidor se caigan."""

    def equity(self, prices=None):
        return float(self.ex.fetch_balance()["total"].get("USDT", 0))

    def norm(self, sym):
        """'BNB/USDT' y 'BNB/USDT:USDT' son el mismo contrato."""
        return self.ex.market(sym)["symbol"]

    def exchange_positions(self):
        return {p["symbol"]: p for p in self.ex.fetch_positions() if abs(float(p.get("contracts") or 0)) > 0}

    def has_position(self, sym, pos=None):
        return self.norm(sym) in self.exchange_positions()

    def prepare(self, sym):
        try:
            self.ex.set_margin_mode("isolated", sym)
        except Exception as e:  # ya estaba en isolated
            log.debug("margin mode: %s", e)
        self.ex.set_leverage(int(self.c.max_leverage), sym)

    def sync_stop(self, sym, pos):
        """Devuelve (estado, precio de salida), igual que en spot."""
        if not self.has_position(sym, pos):
            try:
                self._cancel_stop(sym)
            except Exception as e:
                log.warning("%s: %s", sym, e)
            self.stops.pop(sym, None)
            return "filled", pos["stop"]
        if sym in self.stops:
            return "ok", None
        if self._protect(sym, pos["side"], pos["qty"], pos["stop"]):
            return "replaced", None
        return self._emergency_close(sym, pos["side"], pos["qty"])

    def _enter(self, sym, side, qty, price, stop):
        qty = float(self.ex.amount_to_precision(sym, qty))
        if qty <= 0:
            return None
        order = self.ex.create_order(sym, "market", "buy" if side == "long" else "sell", qty)
        entry = float(order.get("average") or price)
        return dict(side=side, entry=entry, stop=stop, qty=qty, opened=now_text())

    def _place_stop(self, sym, side, qty, stop):
        o = self.ex.create_order(sym, "STOP_MARKET", "sell" if side == "long" else "buy", qty, None,
                                 {"stopPrice": float(self.ex.price_to_precision(sym, stop)), "reduceOnly": True})
        return o["id"]

    def _market_close(self, sym, side, qty):
        return self.ex.create_order(sym, "market", "sell" if side == "long" else "buy", qty, None,
                                    {"reduceOnly": True})


class SpotExecutor(_LiveExecutor):
    """Binance Spot, solo long, sin apalancamiento. El stop vive en el exchange (STOP_LOSS_LIMIT)."""

    def equity(self, prices):
        """USDT de la cuenta más solo las monedas que gestiona el bot (no el resto que tengas).
        El min() evita contar de más si parte ya se vendió (stop ejecutado o venta manual)."""
        bal = self.ex.fetch_balance()["total"]
        e = float(bal.get("USDT", 0))
        for s, p in self.pos.items():
            e += min(p["qty"], float(bal.get(s.split("/")[0], 0))) * prices.get(s, p["entry"])
        return e

    def prepare(self, sym):
        pass

    def sync_stop(self, sym, pos):
        """Comprueba el stop del exchange. Devuelve (estado, precio de salida): "ok", "filled",
        "replaced" (estaba cancelado o faltaba), "sold" o "unprotected"."""
        oid = self.stops.get(sym)
        if oid:
            try:
                o = self.ex.fetch_order(oid, sym)
            except ccxt.OrderNotFound:
                o = {"status": "canceled"}
            status, filled = o.get("status"), float(o.get("filled") or 0)
            if status not in ("closed", "canceled", "expired"):
                return "ok", None
            self.stops.pop(sym, None)
            if status == "closed" and filled >= pos["qty"] * 0.999:
                return "filled", float(o.get("average") or pos["stop"])
            if filled > 0:  # ejecución parcial: se protege lo que queda
                pos["qty"] = float(self.ex.amount_to_precision(sym, pos["qty"] - filled))
            log.warning("%s: el stop estaba %s sin ejecutarse del todo; se repone", sym, status)
        if self._protect(sym, pos["side"], pos["qty"], pos["stop"]):
            return "replaced", None
        return self._emergency_close(sym, pos["side"], pos["qty"])

    def _enter(self, sym, side, qty, price, stop):
        if side != "long":
            return None
        if qty * price < self.c.min_notional:
            log.warning("%s: orden de %.2f USDT bajo el mínimo, no se opera", sym, qty * price)
            return None
        qty = float(self.ex.amount_to_precision(sym, qty))
        order = self.ex.create_order(sym, "market", "buy", qty)
        got = float(order.get("filled") or qty)
        fee_base = sum(float(f["cost"]) for f in (order.get("fees") or []) if f.get("currency") == sym.split("/")[0])
        got = float(self.ex.amount_to_precision(sym, got - fee_base))
        entry = float(order.get("average") or price)
        return dict(side="long", entry=entry, stop=stop, qty=got, opened=now_text())

    def _place_stop(self, sym, side, qty, stop):
        sp = float(self.ex.price_to_precision(sym, stop))
        lp = float(self.ex.price_to_precision(sym, stop * 0.995))
        o = self.ex.create_order(sym, "STOP_LOSS_LIMIT", "sell", float(self.ex.amount_to_precision(sym, qty)), lp,
                                 {"stopPrice": sp, "timeInForce": "GTC"})
        return o["id"]

    def _market_close(self, sym, side, qty):
        return self.ex.create_order(sym, "market", "sell", float(self.ex.amount_to_precision(sym, qty)))
