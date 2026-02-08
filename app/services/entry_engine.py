# app/services/entry_engine.py
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Dict, Any

from app.services.trend_structure_detector import Candle

from app.database import SessionLocal
from app.models.position import Position

class EntrySide(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class EntryType(str, Enum):
    NONE = "NONE"
    PULLBACK = "PULLBACK"


@dataclass
class EntrySignal:
    allowed: bool
    side: EntrySide
    entry_type: EntryType
    symbol: str
    confidence: float
    reason: str
    params: Dict[str, Any]


@dataclass
class EntryConfig:
    ma_fast: int = 7
    ma_slow: int = 25

    rsi_len: int = 14
    rsi_long_min: float = 50.0
    rsi_short_max: float = 50.0

    vol_sma_len: int = 20
    vol_k: float = 0.9  # volume >= vol_sma * vol_k

    pullback_band_pct: float = 0.0015  # 0.15%
    require_reclaim_fast_ma: bool = True


class EntryEngine:
    """
    EntryEngine (trend-following):
    - Chỉ chạy khi regime đã xác định TREND_UP hoặc TREND_DOWN.
    - Anti-FOMO: chỉ entry khi có pullback vào vùng MA và reclaim.
    """

    def __init__(self, config: Optional[EntryConfig] = None):
        self.cfg = config or EntryConfig()

    def generate(
        self,
        *,
        symbol: str,
        side: EntrySide,
        candles_15m: List[Candle],
        context: Optional[Dict[str, Any]] = None,
    ) -> EntrySignal:
        ctx = context or {}

        if side not in (EntrySide.LONG, EntrySide.SHORT):
            return EntrySignal(False, EntrySide.NONE, EntryType.NONE, symbol, 0.0, "Side is not LONG/SHORT", {})

        need = max(self.cfg.ma_slow, self.cfg.rsi_len, self.cfg.vol_sma_len) + 5
        if len(candles_15m) < need:
            return EntrySignal(False, side, EntryType.NONE, symbol, 0.0, "Not enough candles for indicators", {})

        closes = [c.close for c in candles_15m]
        vols = [c.volume for c in candles_15m]

        ma_fast = sma(closes, self.cfg.ma_fast)
        ma_slow = sma(closes, self.cfg.ma_slow)
        rsi_val = rsi(closes, self.cfg.rsi_len)
        vol_sma = sma(vols, self.cfg.vol_sma_len)

        last = candles_15m[-1]
        last_close = last.close
        last_low = last.low
        last_high = last.high
        last_vol = last.volume

        # 1) Trend filter (MA alignment + close vs MA slow)
        if ma_fast is None or ma_slow is None:
            return EntrySignal(False, side, EntryType.NONE, symbol, 0.0, "MA not available", {})

        if side == EntrySide.LONG:
            trend_ok = (ma_fast > ma_slow) and (last_close > ma_slow)
        else:
            trend_ok = (ma_fast < ma_slow) and (last_close < ma_slow)

        if not trend_ok:
            return EntrySignal(
                allowed=False,
                side=side,
                entry_type=EntryType.NONE,
                symbol=symbol,
                confidence=0.25,
                reason="Trend filter not satisfied (MA alignment / close vs MA slow)",
                params=_dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol),
            )

        # 2) Pullback zone + reclaim (anti-FOMO)
        band = self.cfg.pullback_band_pct

        if side == EntrySide.LONG:
            in_zone = (last_low <= ma_fast * (1 + band)) or (last_low <= ma_slow * (1 + band))
            reclaimed = True if not self.cfg.require_reclaim_fast_ma else (last_close >= ma_fast)
        else:
            in_zone = (last_high >= ma_fast * (1 - band)) or (last_high >= ma_slow * (1 - band))
            reclaimed = True if not self.cfg.require_reclaim_fast_ma else (last_close <= ma_fast)

        if not in_zone:
            return EntrySignal(
                False, side, EntryType.NONE, symbol, 0.40,
                "No pullback into MA zone (avoid FOMO)",
                _dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol),
            )

        if not reclaimed:
            return EntrySignal(
                False, side, EntryType.NONE, symbol, 0.45,
                "Pullback detected but no reclaim confirmation",
                _dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol),
            )

        # 3) RSI + Volume confirmation (nhẹ)
        rsi_ok = True
        if rsi_val is not None:
            if side == EntrySide.LONG:
                rsi_ok = rsi_val >= self.cfg.rsi_long_min
            else:
                rsi_ok = rsi_val <= self.cfg.rsi_short_max

        if not rsi_ok:
            return EntrySignal(
                False, side, EntryType.NONE, symbol, 0.50,
                "RSI confirmation not satisfied",
                _dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol),
            )

        vol_ok = True
        if vol_sma is not None:
            vol_ok = last_vol >= vol_sma * self.cfg.vol_k

        if not vol_ok:
            return EntrySignal(
                False, side, EntryType.NONE, symbol, 0.52,
                "Volume too weak vs vol_sma",
                _dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol),
            )

        # 4) Accept entry
        conf = min(0.85, 0.60 + (0.10 if rsi_ok else 0.0) + (0.10 if vol_ok else 0.0))
        return EntrySignal(
            allowed=True,
            side=side,
            entry_type=EntryType.PULLBACK,
            symbol=symbol,
            confidence=conf,
            reason="Trend OK + pullback zone + reclaim + RSI/Volume confirmations",
            params={
                **_dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol),
                "entry_price": last_close,
                "pullback_band_pct": band,
            },
        )


def _dbg(ctx, ma_fast, ma_slow, rsi_val, vol_sma, last_close, last_vol) -> Dict[str, Any]:
    # ctx thường là reg_res.debug từ RegimeEngine để trace nguồn gốc
    out = {
        "ma_fast": ma_fast,
        "ma_slow": ma_slow,
        "rsi": rsi_val,
        "vol_sma": vol_sma,
        "last_close": last_close,
        "last_vol": last_vol,
    }
    # merge một số field quan trọng từ regime debug (nếu có)
    for k in ("mode", "macro_bias", "trend_15m", "macro_reason", "trend_reason", "bos_up", "bos_down", "last_sw_high", "last_sw_low"):
        if k in ctx:
            out[k] = ctx.get(k)
    return out


def sma(values: List[float], length: int) -> Optional[float]:
    if length <= 0 or len(values) < length:
        return None
    window = values[-length:]
    return sum(window) / float(length)


def rsi(closes: List[float], length: int = 14) -> Optional[float]:
    if length <= 0 or len(closes) < length + 1:
        return None
    gains = 0.0
    losses = 0.0
    for i in range(-length, 0):
        change = closes[i] - closes[i - 1]
        if change >= 0:
            gains += change
        else:
            losses += -change
    if gains == 0 and losses == 0:
        return 50.0
    avg_gain = gains / length
    avg_loss = losses / length
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))
