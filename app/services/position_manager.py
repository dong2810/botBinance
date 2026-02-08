# app/services/position_manager.py
from __future__ import annotations

import time
import uuid
from typing import Optional

from app.database import SessionLocal
from app.models.position import Position
from app.models.trade import Trade
from app.models.account import AccountSnapshot


class PositionManager:
    """
    Quản lý vòng đời position:
    - open_position(): ghi vào bảng positions (OPEN ONLY)
    - close_position(): xóa khỏi positions + ghi sang trades + update account_snapshot
    """

    # =========================
    # OPEN POSITION (PAPER)
    # =========================
    def open_position(
        self,
        *,
        symbol: str,
        side: str,                 # LONG / SHORT
        strategy: str,
        regime: str,
        timeframe: str,
        entry_price: float,
        stop_loss: Optional[float],
        take_profit: Optional[float],
        notional_value: float,
        leverage: float = 1.0,
    ) -> bool:
        if entry_price <= 0:
            return False

        now = int(time.time())
        qty = (notional_value * leverage) / entry_price

        db = SessionLocal()
        try:
            # positions chỉ chứa lệnh OPEN → tồn tại là skip
            exists = db.query(Position).filter(Position.symbol == symbol).one_or_none()
            if exists is not None:
                return False

            pos = Position(symbol=symbol)
            pos.side = side
            pos.strategy = strategy
            pos.regime = regime
            pos.timeframe = timeframe

            pos.entry_price = float(entry_price)
            pos.stop_loss = float(stop_loss) if stop_loss is not None else None
            pos.take_profit = float(take_profit) if take_profit is not None else None

            pos.leverage = float(leverage)
            pos.position_size = float(notional_value)
            pos.notional_value = float(notional_value)

            pos.entry_time = now

            pos.current_price = float(entry_price)
            pos.unrealized_pnl = 0.0
            pos.max_profit = 0.0
            pos.max_drawdown = 0.0

            # optional fields (nếu bạn đã thêm)
            if hasattr(pos, "qty"):
                pos.qty = float(qty)
            if hasattr(pos, "fee"):
                pos.fee = 0.0

            db.add(pos)
            db.commit()
            return True
        finally:
            db.close()

    # =========================
    # CLOSE POSITION
    # =========================
    def close_position(
        self,
        *,
        symbol: str,
        exit_price: float,
        exit_reason: str,
    ) -> bool:
        if exit_price <= 0:
            return False

        now = int(time.time())
        db = SessionLocal()
        try:
            pos = db.query(Position).filter(Position.symbol == symbol).one_or_none()
            if pos is None:
                return False

            entry_price = float(pos.entry_price)
            side = pos.side

            # qty fallback
            qty = float(getattr(pos, "qty", 0.0) or 0.0)
            if qty <= 0:
                qty = float(pos.notional_value) / entry_price

            # profit
            if side == "LONG":
                profit = (exit_price - entry_price) * qty
                profit_pct = (exit_price - entry_price) / entry_price
            else:
                profit = (entry_price - exit_price) * qty
                profit_pct = (entry_price - exit_price) / entry_price

            fee = float(getattr(pos, "fee", 0.0) or 0.0)
            net_profit = profit - fee

            # ---- ACCOUNT SNAPSHOT ----
            last_snap = (
                db.query(AccountSnapshot)
                .order_by(AccountSnapshot.time.desc())
                .first()
            )

            balance_before = last_snap.balance if last_snap else 0.0
            balance_after = balance_before + net_profit

            # ---- INSERT TRADE ----
            trade = Trade(
                id=str(uuid.uuid4()),
                order_name=f"{symbol}_{side}_{pos.entry_time}",

                symbol=symbol,
                side=side,
                strategy=pos.strategy,
                regime=pos.regime,
                timeframe=pos.timeframe,

                entry_price=entry_price,
                exit_price=float(exit_price),
                stop_loss=pos.stop_loss,
                take_profit=pos.take_profit,

                leverage=pos.leverage,
                position_size=pos.position_size,
                notional_value=pos.notional_value,

                balance_before=balance_before,
                balance_after=balance_after,

                profit=profit,
                profit_pct=profit_pct * 100.0,
                fee=fee,
                net_profit=net_profit,

                entry_time=pos.entry_time,
                exit_time=now,
                duration_sec=now - pos.entry_time,

                exit_reason=exit_reason,
            )

            db.add(trade)

            # ---- NEW ACCOUNT SNAPSHOT ----
            snap = AccountSnapshot(
                time=now,
                balance=balance_after,
                equity=balance_after,
                unrealized_pnl=0.0,
            )
            db.add(snap)

            # ---- REMOVE OPEN POSITION ----
            db.delete(pos)

            db.commit()
            return True
        finally:
            db.close()
