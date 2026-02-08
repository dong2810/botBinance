# app/models/__init__.py

from app.database import Base, engine

from .trade import Trade
from .position import Position
from .account import AccountSnapshot
from .stats import DailyStats, StrategyStats, RegimeStats
from .system import SystemState, SystemLog


def init_db() -> None:
    """Tạo toàn bộ bảng trong DB nếu chưa có."""
    Base.metadata.create_all(bind=engine)
