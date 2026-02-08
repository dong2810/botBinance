# app/models/account.py
from sqlalchemy import Column, Float, Integer
from app.database import Base


class AccountSnapshot(Base):
    __tablename__ = "account_snapshot"

    time = Column(Integer, primary_key=True)
    balance = Column(Float)
    equity = Column(Float)
    unrealized_pnl = Column(Float)
    