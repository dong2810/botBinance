# app/services/macro_bias_detector.py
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


class MacroBias(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    NEUTRAL = "NEUTRAL"


@dataclass
class MacroBiasResult:
    bias: MacroBias
    ma: Optional[float]
    slope: Optional[float]
    price: float
    reason: str


class MacroBiasDetector:
    """
    1H bias: chậm & chắc.
    MA chỉ là filter phụ (guardrail), không phải core trend.
    """

    def __init__(self, ma_period: int = 100, slope_threshold: float = 0.0002, min_candles: int = 150):
        self.ma_period = ma_period
        self.slope_threshold = slope_threshold
        self.min_candles = min_candles

    def _sma(self, values: List[float], period: int) -> Optional[float]:
        if len(values) < period:
            return None
        return sum(values[-period:]) / period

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

    def detect(self, candles: List[Candle]) -> MacroBiasResult:
        if len(candles) < self.min_candles:
            price = candles[-1].close if candles else 0.0
            return MacroBiasResult(MacroBias.NEUTRAL, None, None, price, "not_enough_candles")

        closes = [c.close for c in candles]
        price = closes[-1]

        ma = self._sma(closes, self.ma_period)
        if ma is None:
            return MacroBiasResult(MacroBias.NEUTRAL, None, None, price, "ma_unavailable")

        prev_ma = self._sma(closes[:-1], self.ma_period)
        slope = None
        if prev_ma and prev_ma != 0:
            slope = (ma - prev_ma) / prev_ma

        # Guardrail: giá so với MA + slope cùng hướng thì bias rõ
        if slope is not None and price > ma and slope > self.slope_threshold:
            return MacroBiasResult(MacroBias.UP, ma, slope, price, "price>ma_and_slope_up")
        if slope is not None and price < ma and slope < -self.slope_threshold:
            return MacroBiasResult(MacroBias.DOWN, ma, slope, price, "price<ma_and_slope_down")
        return MacroBiasResult(MacroBias.NEUTRAL, ma, slope, price, "neutral_guardrail")
