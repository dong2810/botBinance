# app/models/trade.py
from sqlalchemy import Column, String, Float, Integer
from app.database import Base


class Trade(Base):
    __tablename__ = "trades"

    id = Column(String, primary_key=True, index=True)
    order_name = Column(String, index=True)

    symbol = Column(String, index=True)
    side = Column(String)           # LONG / SHORT
    strategy = Column(String)
    regime = Column(String)
    timeframe = Column(String)

    entry_price = Column(Float)
    exit_price = Column(Float)
    stop_loss = Column(Float)
    take_profit = Column(Float)

    leverage = Column(Float)
    position_size = Column(Float)
    notional_value = Column(Float)

    balance_before = Column(Float)
    balance_after = Column(Float)

    profit = Column(Float)
    profit_pct = Column(Float)
    fee = Column(Float)
    net_profit = Column(Float)

    entry_time = Column(Integer, index=True)
    exit_time = Column(Integer)
    duration_sec = Column(Integer)

    exit_reason = Column(String)
