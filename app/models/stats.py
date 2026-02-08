# app/models/stats.py
from sqlalchemy import Column, String, Float, Integer
from app.database import Base


class DailyStats(Base):
    __tablename__ = "daily_stats"

    date = Column(String, primary_key=True)   # "YYYY-MM-DD"

    start_balance = Column(Float)
    end_balance = Column(Float)

    total_trades = Column(Integer)
    win_trades = Column(Integer)
    loss_trades = Column(Integer)

    profit = Column(Float)
    profit_pct = Column(Float)
    max_drawdown = Column(Float)


class StrategyStats(Base):
    __tablename__ = "strategy_stats"

    strategy = Column(String, primary_key=True)

    total_trades = Column(Integer)
    win_rate = Column(Float)

    profit = Column(Float)
    avg_profit = Column(Float)
    avg_loss = Column(Float)
    expectancy = Column(Float)


class RegimeStats(Base):
    __tablename__ = "regime_stats"

    regime = Column(String, primary_key=True)

    total_trades = Column(Integer)
    win_rate = Column(Float)

    profit = Column(Float)
    avg_profit = Column(Float)
    avg_loss = Column(Float)
