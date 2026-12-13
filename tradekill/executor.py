import logging
log = logging.getLogger("tradekill")


class PaperExecutor:
    """Simula fills con precios reales de mercado, sin tocar dinero."""

    def __init__(self, c, equity=10_000.0):
        self.c, self.cash, self.pos = c, equity, {}

    def equity(self, prices):
        e = self.cash
        for s, p in self.pos.items():
            e += (prices[s] - p["entry"]) * p["qty"] * (1 if p["side"] == "long" else -1)
        return e

    def open(self, sym, side, qty, price, stop):
        px = price * (1 + self.c.slippage if side == "long" else 1 - self.c.slippage)
        self.cash -= qty * px * self.c.fee
        self.pos[sym] = dict(side=side, entry=px, stop=stop, qty=qty)
        return self.pos[sym]

    def close(self, sym, price, why=""):
        p = self.pos.pop(sym)
        s = 1 if p["side"] == "long" else -1
        px = price * (1 - self.c.slippage if s == 1 else 1 + self.c.slippage)
        pnl = (px - p["entry"]) * p["qty"] * s - px * p["qty"] * self.c.fee
        self.cash += pnl
        log.info("PAPER cierre %s %s pnl=%.2f (%s)", sym, p["side"], pnl, why)

    def move_stop(self, sym, stop):
        self.pos[sym]["stop"] = stop

    def has_position(self, sym, pos=None):
        return sym in self.pos

    def check_stops(self, sym, high, low):
        p = self.pos.get(sym)
        if p and ((p["side"] == "long" and low <= p["stop"]) or (p["side"] == "short" and high >= p["stop"])):
            self.close(sym, p["stop"], "stop")
            return True
        return False


class ExchangeExecutor:
    """Binance USDT-M Futures vía ccxt (testnet o real). Cada posición lleva un stop en el exchange,
    así que protege la cuenta aunque el bot o el servidor se caigan."""

    def __init__(self, ex, c):
        self.ex, self.c, self.stops = ex, c, {}
        self.ex.load_markets()

    def equity(self, prices=None):
        return float(self.ex.fetch_balance()["total"].get("USDT", 0))

    def exchange_positions(self):
        return {p["symbol"]: p for p in self.ex.fetch_positions() if abs(float(p.get("contracts") or 0)) > 0}

    def has_position(self, sym, pos=None):
        return sym in self.exchange_positions()

    def prepare(self, sym):
        try:
            self.ex.set_margin_mode("isolated", sym)
        except Exception as e:  # ya estaba en isolated
            log.debug("margin mode: %s", e)
        self.ex.set_leverage(int(self.c.max_leverage), sym)

    def open(self, sym, side, qty, price, stop):
        qty = float(self.ex.amount_to_precision(sym, qty))
        if qty <= 0:
            return None
        buy = side == "long"
        order = self.ex.create_order(sym, "market", "buy" if buy else "sell", qty)
        entry = float(order.get("average") or price)
        self._set_stop(sym, side, qty, stop)
        return dict(side=side, entry=entry, stop=stop, qty=qty)

    def _set_stop(self, sym, side, qty, stop):
        self._cancel_stop(sym)
        o = self.ex.create_order(sym, "STOP_MARKET", "sell" if side == "long" else "buy", qty, None,
                                 {"stopPrice": float(self.ex.price_to_precision(sym, stop)), "reduceOnly": True})
        self.stops[sym] = o["id"]

    def _cancel_stop(self, sym):
        oid = self.stops.pop(sym, None)
        if oid:
            try:
                self.ex.cancel_order(oid, sym)
            except Exception as e:
                log.warning("no se pudo cancelar stop %s: %s", oid, e)

    def move_stop(self, sym, stop, side=None, qty=None):
        self._set_stop(sym, side, qty, stop)

    def close(self, sym, side, qty):
        self._cancel_stop(sym)
        self.ex.create_order(sym, "market", "sell" if side == "long" else "buy", qty, None, {"reduceOnly": True})


class SpotExecutor:
    """Binance Spot, solo long, sin apalancamiento. El stop vive en el exchange (STOP_LOSS_LIMIT)."""

    def __init__(self, ex, c):
        self.ex, self.c, self.stops = ex, c, {}
        self.ex.load_markets()

    def equity(self, prices):
        bal = self.ex.fetch_balance()["total"]
        e = float(bal.get("USDT", 0))
        for s, px in prices.items():
            e += float(bal.get(s.split("/")[0], 0)) * px
        return e

    def prepare(self, sym):
        pass

    def has_position(self, sym, pos=None):
        oid = self.stops.get(sym)
        if not oid:
            return pos is not None and False
        return self.ex.fetch_order(oid, sym)["status"] not in ("closed", "canceled", "expired")

    def open(self, sym, side, qty, price, stop):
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
        self._set_stop(sym, got, stop)
        return dict(side="long", entry=entry, stop=stop, qty=got)

    def _set_stop(self, sym, qty, stop):
        self._cancel_stop(sym)
        sp = float(self.ex.price_to_precision(sym, stop))
        lp = float(self.ex.price_to_precision(sym, stop * 0.995))
        o = self.ex.create_order(sym, "STOP_LOSS_LIMIT", "sell", qty, lp,
                                 {"stopPrice": sp, "timeInForce": "GTC"})
        self.stops[sym] = o["id"]

    def _cancel_stop(self, sym):
        oid = self.stops.pop(sym, None)
        if oid:
            try:
                self.ex.cancel_order(oid, sym)
            except Exception as e:
                log.warning("no se pudo cancelar stop %s: %s", oid, e)

    def move_stop(self, sym, stop, side=None, qty=None):
        self._set_stop(sym, qty, stop)

    def close(self, sym, side, qty):
        self._cancel_stop(sym)
        self.ex.create_order(sym, "market", "sell", float(self.ex.amount_to_precision(sym, qty)))
