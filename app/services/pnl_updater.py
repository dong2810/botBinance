# app/services/pnl_updater.py
from __future__ import annotations

import time
from typing import Optional, Tuple

from app.database import SessionLocal
from app.models.position import Position
from app.models.account import AccountSnapshot
from app.binance_client import BinanceFuturesDataClient


class PnLUpdater:
    """
    Paper PnL Updater:
    - Đọc các positions đang OPEN (bảng positions)
    - Lấy giá hiện tại (paper) và update:
        + current_price
        + unrealized_pnl
        + max_profit
        + max_drawdown
    - Ghi account_snapshot:
        + balance: lấy từ snapshot gần nhất (không đổi khi chưa đóng lệnh)
        + unrealized_pnl: tổng của positions
        + equity = balance + unrealized_pnl
    """

    def __init__(self, timeframe_price: str = "15m"):
        self.timeframe_price = timeframe_price  # dùng close candle 15m làm "giá hiện tại" cho paper

    # -------------------------
    # public
    # -------------------------
    def update_all(self, client: BinanceFuturesDataClient) -> None:
        now = int(time.time())
        db = SessionLocal()
        try:
            positions = db.query(Position).all()
            if not positions:
                # vẫn có thể ghi snapshot nếu bạn muốn, nhưng thường không cần
                return

            total_unrealized = 0.0

            for pos in positions:
                symbol = pos.symbol
                current_price = self._get_paper_price(client, symbol)
                if current_price is None or current_price <= 0:
                    continue

                # update position metrics
                u = self._calc_unrealized(pos, current_price)

                pos.current_price = float(current_price)
                pos.unrealized_pnl = float(u)

                # update peaks (max_profit / max_drawdown)
                prev_max_profit = float(pos.max_profit or 0.0)
                prev_max_dd = float(pos.max_drawdown or 0.0)

                if u > prev_max_profit:
                    pos.max_profit = float(u)

                # max_drawdown: lưu giá trị âm sâu nhất (ví dụ -12.3)
                if u < prev_max_dd:
                    pos.max_drawdown = float(u)

                total_unrealized += float(u)

            # ---- account snapshot ----
            last_snap = (
                db.query(AccountSnapshot)
                .order_by(AccountSnapshot.time.desc())
                .first()
            )
            balance = float(last_snap.balance) if last_snap and last_snap.balance is not None else 0.0
            equity = balance + total_unrealized

            # tránh lỗi PK trùng time nếu update quá nhanh trong cùng 1 giây:
            snap = db.query(AccountSnapshot).filter(AccountSnapshot.time == now).one_or_none()
            if snap is None:
                snap = AccountSnapshot(time=now, balance=balance, equity=equity, unrealized_pnl=total_unrealized)
                db.add(snap)
            else:
                snap.balance = balance
                snap.equity = equity
                snap.unrealized_pnl = total_unrealized

            db.commit()

        finally:
            db.close()

    # -------------------------
    # internal helpers
    # -------------------------
    def _get_paper_price(self, client: BinanceFuturesDataClient, symbol: str) -> Optional[float]:
        """
        Paper price = last close của timeframe (default 15m).
        Ưu điểm: không cần thêm endpoint mới trong Binance client của bạn.
        """
        try:
            if self.timeframe_price == "15m":
                kl = client.klines_15m(symbol, limit=2)
            elif self.timeframe_price == "1h":
                kl = client.klines_1h(symbol, limit=2)
            else:
                # fallback
                kl = client.klines_15m(symbol, limit=2)

            if not kl:
                return None

            # Binance kline: [open_time, open, high, low, close, volume, ...]
            last_close = float(kl[-1][4])
            return last_close
        except Exception:
            return None

    def _calc_unrealized(self, pos: Position, current_price: float) -> float:
        """
        Unrealized PnL (paper):
        - qty: nếu Position có qty thì dùng
        - nếu không: qty = (notional_value * leverage) / entry_price
        """
        entry = float(pos.entry_price or 0.0)
        if entry <= 0:
            return 0.0

        side = (pos.side or "LONG").upper()
        notional = float(pos.notional_value or 0.0)
        leverage = float(pos.leverage or 1.0)

        qty = float(getattr(pos, "qty", 0.0) or 0.0)
        if qty <= 0:
            # paper qty
            qty = (notional * leverage) / entry if entry > 0 else 0.0

        if side == "LONG":
            return (current_price - entry) * qty
        else:
            return (entry - current_price) * qty
