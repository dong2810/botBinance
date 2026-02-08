# app/services/regime_engine.py
from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from app.binance_client import BinanceFuturesDataClient
from app.services.state_store import StateStore
from app.services.macro_bias_detector import MacroBiasDetector, MacroBias
from app.services.trend_structure_detector import TrendStructureDetector, TrendLabel
from typing import List
from app.services.trend_structure_detector import Candle

class MarketMode(str, Enum):
    TREND_UP = "TREND_UP"
    TREND_DOWN = "TREND_DOWN"
    SIDEWAY = "SIDEWAY"


@dataclass
class RegimeResult:
    mode: MarketMode
    macro_bias: str
    trend_15m: str
    updated_at: int
    debug: dict
    candles_15m: List[Candle]


class RegimeEngine:
    """
    Phase 1:
    - Lấy 1H + 15m candles
    - 1H => macro bias (guardrail)
    - 15m => market structure + BOS (core)
    - Output chỉ: TREND_UP / TREND_DOWN / SIDEWAY
    - Không có NO_TRADE ở phase 1
    """

    def __init__(
        self,
        data_client: BinanceFuturesDataClient,
        state_store: StateStore,
        symbol: str = "BTCUSDT",
    ):
        self.client = data_client
        self.store = state_store
        self.symbol = symbol

        self.macro = MacroBiasDetector()
        self.trend15 = TrendStructureDetector()

    # keys in system_state
    def _key_mode(self) -> str:
        return f"market_mode:{self.symbol}"

    def _key_mode_at(self) -> str:
        return f"market_mode_updated_at:{self.symbol}"

    def evaluate(self) -> RegimeResult:
        now = int(time.time())

        # 1) fetch data
        kl_1h = self.client.klines_1h(self.symbol, limit=300)
        kl_15 = self.client.klines_15m(self.symbol, limit=500)

        candles_1h = self.macro.from_binance_klines(kl_1h)
        candles_15 = self.trend15.from_binance_klines(kl_15)

        # 2) detectors
        macro_res = self.macro.detect(candles_1h)
        trend_res = self.trend15.detect(candles_15)

        macro_bias = macro_res.bias
        trend_15m = trend_res.label

        # 3) combine logic (gating)
        # Core: structure + BOS trên 15m
        # Guardrail: 1H bias không cho trade ngược hướng
        if trend_15m == TrendLabel.UP and macro_bias in (MacroBias.UP, MacroBias.NEUTRAL):
            mode = MarketMode.TREND_UP
        elif trend_15m == TrendLabel.DOWN and macro_bias in (MacroBias.DOWN, MacroBias.NEUTRAL):
            mode = MarketMode.TREND_DOWN
        else:
            # nếu 15m không xác nhận trend hoặc bị macro chặn => SIDEWAY
            mode = MarketMode.SIDEWAY

        debug = {
            "symbol": self.symbol,
            "macro_bias": macro_bias.value,
            "macro_reason": macro_res.reason,
            "macro_ma": macro_res.ma,
            "macro_slope": macro_res.slope,
            "trend_15m": trend_15m.value,
            "trend_reason": trend_res.reason,
            "last_sw_high": trend_res.last_sw_high,
            "last_sw_low": trend_res.last_sw_low,
            "hh_hl_ok": trend_res.hh_hl_ok,
            "ll_lh_ok": trend_res.ll_lh_ok,
            "bos_up": trend_res.bos_up,
            "bos_down": trend_res.bos_down,
        }

        return RegimeResult(
            mode=mode,
            macro_bias=macro_bias.value,
            trend_15m=trend_15m.value,
            updated_at=now,
            debug=debug,
            candles_15m=candles_15,
        )

    def persist(self, res: RegimeResult) -> None:
        key_mode = self._key_mode()
        key_at = self._key_mode_at()

        prev_mode = self.store.get_state(key_mode)
        self.store.set_state(key_mode, res.mode.value)
        self.store.set_state(key_at, str(res.updated_at))

        if prev_mode != res.mode.value:
            self.store.log(
                level="INFO",
                source="RegimeEngine",
                message=f"[{self.symbol}] Market mode changed: {prev_mode} -> {res.mode.value}",
                context=res.debug,
            )

