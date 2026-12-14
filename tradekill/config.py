import os
from dataclasses import dataclass, field


@dataclass
class Config:
    market: str = "spot"               # "spot" (solo long) o "futures" (long y short)
    symbols: list = field(default_factory=lambda: ["BNB/USDT"])
    timeframe: str = "4h"
    # Estrategia: ruptura de canal Donchian con filtro de tendencia EMA
    entry_lookback: int = 20
    exit_lookback: int = 10
    ema_trend: int = 200
    atr_period: int = 14
    atr_stop_mult: float = 3.0
    # Riesgo
    risk_per_trade: float = 0.05       # 5% del capital arriesgado por operación (con 10 USDT, 1% da órdenes bajo el mínimo de Binance)
    max_leverage: float = 1.0          # sin apalancamiento por defecto
    max_total_leverage: float = 1.0
    daily_loss_limit: float = 0.02     # se detiene el día si pierde 2%
    max_drawdown: float = 0.10         # kill switch: se detiene si cae 10% desde el máximo
    # Costes (para backtest y paper)
    fee: float = None                  # por lado; si no se indica: 0.1% spot, 0.05% futuros
    slippage: float = 0.0002
    allow_short: bool = False          # el short solo existe en futuros; se ignora en spot

    min_notional: float = 5.5          # mínimo de orden de Binance (aprox 5 USDT) con margen
    # Solo cuenta al crear un estado nuevo de paper; uno existente conserva su efectivo
    paper_equity: float = field(default_factory=lambda: float(os.getenv("TK_PAPER_EQUITY") or 10_000))
    max_signal_delay: int = 600        # segundos tras el cierre de vela; después no se abre

    def __post_init__(self):
        if self.fee is None:
            self.fee = 0.001 if self.market == "spot" else 0.0005

    def shorts_enabled(self):
        return self.market == "futures" and self.allow_short
