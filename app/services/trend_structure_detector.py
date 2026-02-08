# app/services/trend_structure_detector.py
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional


@dataclass
class Candle:
    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class TrendLabel(str, Enum):
    NONE = "NONE"
    UP = "UP"
    DOWN = "DOWN"


@dataclass
class TrendResult:
    label: TrendLabel
    last_sw_high: Optional[float]
    last_sw_low: Optional[float]
    hh_hl_ok: bool
    ll_lh_ok: bool
    bos_up: bool
    bos_down: bool
    reason: str


class TrendStructureDetector:
    """
    15m action-trend detection using:
    - Market Structure: HH/HL (up) or LL/LH (down)
    - BOS confirm: close breaks last swing high/low with a small buffer
    """

    def __init__(
        self,
        swing_lookback: int = 3,
        min_swings: int = 6,
        bos_buffer_pct: float = 0.0005,  # 0.05% buffer
    ):
        self.swing_lookback = swing_lookback
        self.min_swings = min_swings
        self.bos_buffer_pct = bos_buffer_pct

    def _find_swings(self, candles: List[Candle]) -> List[tuple[int, str, float]]:
        lb = self.swing_lookback
        n = len(candles)
        swings: List[tuple[int, str, float]] = []
        if n < 2 * lb + 1:
            return swings

        for i in range(lb, n - lb):
            hi = candles[i].high
            lo = candles[i].low
            is_high = all(hi >= candles[j].high for j in range(i - lb, i + lb + 1))
            is_low = all(lo <= candles[j].low for j in range(i - lb, i + lb + 1))
            if is_high:
                swings.append((i, "H", hi))
            if is_low:
                swings.append((i, "L", lo))

        swings.sort(key=lambda x: x[0])
        return swings

    @staticmethod
    def from_binance_klines(klines: list[list]) -> List[Candle]:
        candles: List[Candle] = []
        for k in klines:
            candles.append(
                Candle(
                    open_time=int(k[0]),
                    open=float(k[1]),
                    high=float(k[2]),
                    low=float(k[3]),
                    close=float(k[4]),
                    volume=float(k[5]),
                )
            )
        return candles

    def detect(self, candles: List[Candle]) -> TrendResult:
        swings = self._find_swings(candles)
        if len(swings) < self.min_swings:
            return TrendResult(
                label=TrendLabel.NONE,
                last_sw_high=None,
                last_sw_low=None,
                hh_hl_ok=False,
                ll_lh_ok=False,
                bos_up=False,
                bos_down=False,
                reason="not_enough_swings",
            )

        highs = [p for _, t, p in swings if t == "H"]
        lows = [p for _, t, p in swings if t == "L"]
        last_high = highs[-1] if highs else None
        last_low = lows[-1] if lows else None

        hh_hl_ok = False
        ll_lh_ok = False

        if len(highs) >= 2 and len(lows) >= 2:
            h1, h2 = highs[-2], highs[-1]
            l1, l2 = lows[-2], lows[-1]
            hh_hl_ok = (h2 > h1) and (l2 > l1)
            ll_lh_ok = (h2 < h1) and (l2 < l1)

        last_close = candles[-1].close
        bos_up = False
        bos_down = False

        if last_high is not None:
            bos_up = last_close > last_high * (1 + self.bos_buffer_pct)

        if last_low is not None:
            bos_down = last_close < last_low * (1 - self.bos_buffer_pct)

        if hh_hl_ok and bos_up:
            return TrendResult(
                label=TrendLabel.UP,
                last_sw_high=last_high,
                last_sw_low=last_low,
                hh_hl_ok=hh_hl_ok,
                ll_lh_ok=ll_lh_ok,
                bos_up=bos_up,
                bos_down=bos_down,
                reason="HHHL_and_BOS_up",
            )

        if ll_lh_ok and bos_down:
            return TrendResult(
                label=TrendLabel.DOWN,
                last_sw_high=last_high,
                last_sw_low=last_low,
                hh_hl_ok=hh_hl_ok,
                ll_lh_ok=ll_lh_ok,
                bos_up=bos_up,
                bos_down=bos_down,
                reason="LLLH_and_BOS_down",
            )

        return TrendResult(
            label=TrendLabel.NONE,
            last_sw_high=last_high,
            last_sw_low=last_low,
            hh_hl_ok=hh_hl_ok,
            ll_lh_ok=ll_lh_ok,
            bos_up=bos_up,
            bos_down=bos_down,
            reason="no_confirmed_structure",
        )
