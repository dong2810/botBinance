# app/models/system.py
from sqlalchemy import Column, String, Integer
from app.database import Base


class SystemState(Base):
    __tablename__ = "system_state"

    key = Column(String, primary_key=True)
    value = Column(String)
    updated_at = Column(Integer)  # unix timestamp


class SystemLog(Base):
    __tablename__ = "system_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    time = Column(Integer, index=True)   # unix timestamp

    level = Column(String)      # INFO / WARNING / ERROR
    source = Column(String)     # TrendBot / RegimeEngine / API / ...
    message = Column(String)
    context = Column(String)    # JSON/text (tùy bạn)
