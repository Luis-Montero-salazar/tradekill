"""Control de riesgo. Es la parte más importante del bot."""
from datetime import date, datetime, timezone


def position_size(equity, entry, stop, c, other_notional=0.0):
    """Cantidad (en monedas) tal que si salta el stop se pierde risk_per_trade del capital.
    Limitada por apalancamiento por posición y por exposición total."""
    dist = abs(entry - stop)
    if dist <= 0 or entry <= 0 or equity <= 0:
        return 0.0
    qty = (equity * c.risk_per_trade) / dist
    max_notional = equity * c.max_leverage
    room = equity * c.max_total_leverage - other_notional
    notional = min(qty * entry, max_notional, max(room, 0.0))
    return max(notional / entry, 0.0)


class RiskGuard:
    """Frena la operativa si se pierde demasiado en el día o en total."""

    def __init__(self, c, equity=None):
        """Con equity=None, el máximo y el inicio del día se toman del primer update()."""
        self.c = c
        self.peak = equity
        self.day = self._today()
        self.day_start = equity
        self.halted = False
        self.reason = ""

    @staticmethod
    def _today():
        return datetime.now(timezone.utc).date()

    def to_dict(self):
        return dict(peak=self.peak, day=self.day.isoformat(), day_start=self.day_start,
                    halted=self.halted, reason=self.reason)

    def load(self, d):
        """Recupera lo guardado en el estado, para que un reinicio no borre los frenos."""
        if not d:
            return
        self.peak, self.day_start = d.get("peak"), d.get("day_start")
        if d.get("day"):
            self.day = date.fromisoformat(d["day"])
        self.halted, self.reason = bool(d.get("halted")), d.get("reason", "")

    def update(self, equity, now_day=None):
        if self.peak is None:
            self.peak = equity
        if self.day_start is None:
            self.day_start = equity
        day = now_day or self._today()
        if day != self.day:
            self.day, self.day_start = day, equity
        self.peak = max(self.peak, equity)
        if equity <= self.peak * (1 - self.c.max_drawdown):
            self.halted, self.reason = True, "KILL SWITCH: drawdown máximo alcanzado"
        return self.can_open(equity)

    def can_open(self, equity):
        if self.halted:
            return False
        if equity <= self.day_start * (1 - self.c.daily_loss_limit):
            return False  # pausa solo por hoy, se reactiva al día siguiente
        return True
