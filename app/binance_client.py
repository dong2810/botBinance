# app/binance_client.py
from __future__ import annotations

from binance.client import Client

class BinanceFuturesDataClient:
    """
    Chỉ làm nhiệm vụ lấy dữ liệu (klines) từ Binance Futures.
    Phase 1: read-only.
    """

    def __init__(self, api_key: str, api_secret: str, testnet: bool = False):
        self.client = Client(api_key=api_key, api_secret=api_secret, testnet=testnet)

    def klines_1h(self, symbol: str, limit: int = 300) -> list[list]:
        return self.client.futures_klines(
            symbol=symbol,
            interval=Client.KLINE_INTERVAL_1HOUR,
            limit=limit,
        )

    def klines_15m(self, symbol: str, limit: int = 500) -> list[list]:
        return self.client.futures_klines(
            symbol=symbol,
            interval=Client.KLINE_INTERVAL_15MINUTE,
            limit=limit,
        )
