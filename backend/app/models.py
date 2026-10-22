from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text
from .database import Base

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(100)); email = Column(String(120), unique=True, index=True)
    phone = Column(String(15)); password_hash = Column(String(200))
    role = Column(String(20), default="member")            # member | organizer | admin
    kyc_status = Column(String(20), default="pending")     # pending | verified
    pan = Column(String(10), unique=True, nullable=True)
    aadhaar_hash = Column(String(64), unique=True, nullable=True)
    aadhaar_last4 = Column(String(4), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class ChitGroup(Base):
    __tablename__ = "chit_groups"
    id = Column(Integer, primary_key=True)
    name = Column(String(120)); organizer_id = Column(Integer, ForeignKey("users.id"))
    chit_value = Column(Float); members_count = Column(Integer); monthly_amount = Column(Float)
    max_discount_pct = Column(Float, default=30); commission_pct = Column(Float, default=5)
    status = Column(String(20), default="open")            # open | active | completed
    current_month = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

class Membership(Base):
    __tablename__ = "memberships"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("chit_groups.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    has_won = Column(Boolean, default=False); won_month = Column(Integer, nullable=True)

class Auction(Base):
    __tablename__ = "auctions"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("chit_groups.id"), index=True)
    month = Column(Integer); status = Column(String(10), default="open")
    opens_at = Column(DateTime); closes_at = Column(DateTime); closed_at = Column(DateTime, nullable=True)
    winner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    discount = Column(Float, default=0); payout = Column(Float, default=0)
    commission = Column(Float, default=0); dividend = Column(Float, default=0)
    risk = Column(Float, default=0)

class Bid(Base):
    __tablename__ = "bids"
    id = Column(Integer, primary_key=True)
    auction_id = Column(Integer, ForeignKey("auctions.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    amount = Column(Float); ip = Column(String(60))
    created_at = Column(DateTime, default=datetime.utcnow)

class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("chit_groups.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    month = Column(Integer); amount = Column(Float); late_fee = Column(Float, default=0)
    status = Column(String(10), default="due")             # due | paid
    order_id = Column(String(60), nullable=True); payment_id = Column(String(60), nullable=True)
    due_date = Column(DateTime); paid_at = Column(DateTime, nullable=True)

class Dividend(Base):
    __tablename__ = "dividends"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, ForeignKey("chit_groups.id"))
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    month = Column(Integer); amount = Column(Float)

class FraudAlert(Base):
    __tablename__ = "fraud_alerts"
    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, nullable=True); auction_id = Column(Integer, nullable=True)
    organizer_id = Column(Integer, nullable=True)
    kind = Column(String(60)); severity = Column(String(10)); risk = Column(Float)
    details = Column(Text); status = Column(String(10), default="open")
    created_at = Column(DateTime, default=datetime.utcnow)

class Ledger(Base):
    __tablename__ = "ledger"
    id = Column(Integer, primary_key=True)
    event = Column(String(40)); payload = Column(Text)
    prev_hash = Column(String(64)); hash = Column(String(64))
    created_at = Column(DateTime)