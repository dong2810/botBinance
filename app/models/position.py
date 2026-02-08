# app/models/position.py
from sqlalchemy import Column, String, Float, Integer
from app.database import Base


class Position(Base):
    __tablename__ = "positions"

    symbol = Column(String, primary_key=True)

    side = Column(String)             # LONG / SHORT
    strategy = Column(String)         # trend_confirmed
    regime = Column(String)

    entry_price = Column(Float)
    stop_loss = Column(Float)
    take_profit = Column(Float)

    leverage = Column(Float, default=1.0)
    position_size = Column(Float)
    notional_value = Column(Float)
    qty = Column(Float)               # quantity = notional / entry_price

    entry_time = Column(Integer)

    current_price = Column(Float)
    unrealized_pnl = Column(Float)

    max_profit = Column(Float)
    max_drawdown = Column(Float)

    exit_price = Column(Float)
    exit_time = Column(Integer)
    realized_pnl = Column(Float)

    updated_at = Column(Integer)
