import os
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./chitfund.db")
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
AUCTION_MINUTES = int(os.getenv("AUCTION_MINUTES", "60"))
DUE_DAYS = int(os.getenv("DUE_DAYS", "7"))