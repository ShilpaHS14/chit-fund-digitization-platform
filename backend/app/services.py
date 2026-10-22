import hashlib, hmac, json, random, secrets
from datetime import datetime, timedelta
from . import models as m
from .config import AUCTION_MINUTES, DUE_DAYS, RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET
from .fraud import analyze

# ---------- tamper-proof ledger (hash chain) ----------
def _hash(prev, event, body, ts):
    return hashlib.sha256(f"{prev}|{event}|{body}|{ts.isoformat()}".encode()).hexdigest()

def log(db, event, payload):
    last = db.query(m.Ledger).order_by(m.Ledger.id.desc()).first()
    prev = last.hash if last else "GENESIS"
    body = json.dumps(payload, sort_keys=True, default=str)
    ts = datetime.utcnow().replace(microsecond=0)
    db.add(m.Ledger(event=event, payload=body, prev_hash=prev, hash=_hash(prev, event, body, ts), created_at=ts))
    db.flush()

def verify_chain(db):
    prev, n = "GENESIS", 0
    for e in db.query(m.Ledger).order_by(m.Ledger.id):
        ok = e.prev_hash == prev and e.hash == _hash(prev, e.event, e.payload, e.created_at.replace(microsecond=0))
        if not ok:
            return {"valid": False, "broken_at": e.id, "entries": n}
        prev, n = e.hash, n + 1
    return {"valid": True, "entries": n}

# ---------- KYC ----------
_d = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
      [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
      [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_p = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
      [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]
_inv = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]

def verhoeff_ok(num):
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _d[c][_p[i % 8][int(ch)]]
    return c == 0

def make_aadhaar(base11):  # used only by seed.py to make valid demo numbers
    c = 0
    for i, ch in enumerate(reversed(base11)):
        c = _d[c][_p[(i + 1) % 8][int(ch)]]
    return base11 + str(_inv[c])

# ---------- credit score ----------
def credit_score(db, uid):
    s, now = 600, datetime.utcnow()
    for p in db.query(m.Payment).filter_by(user_id=uid):
        if p.status == "paid": s += 8 if p.late_fee == 0 else -15
        elif p.due_date < now - timedelta(days=30): s -= 60
        elif p.due_date < now: s -= 20
    return max(300, min(900, s))

def credit_label(s):
    return "Excellent" if s >= 750 else "Good" if s >= 650 else "Fair" if s >= 550 else "Risky"

# ---------- chit maths ----------
def settle(g, discount):
    commission = g.chit_value * g.commission_pct / 100
    payout = g.chit_value - discount
    dividend = max(0.0, discount - commission) / g.members_count
    return round(payout, 2), round(commission, 2), round(dividend, 2)

def late_fee(amount, due, now):
    return round(amount * min(0.05, 0.001 * max(0, (now - due).days)), 2)

def make_dues(db, g, month, dividend=0.0):
    due = datetime.utcnow() + timedelta(days=DUE_DAYS)
    for ms in db.query(m.Membership).filter_by(group_id=g.id):
        db.add(m.Payment(group_id=g.id, user_id=ms.user_id, month=month,
                         amount=round(g.monthly_amount - dividend, 2), due_date=due))

def open_auction(db, g, month):
    now = datetime.utcnow()
    db.add(m.Auction(group_id=g.id, month=month, opens_at=now, closes_at=now + timedelta(minutes=AUCTION_MINUTES)))

def start_group(db, g):
    g.status, g.current_month = "active", 1
    make_dues(db, g, 1)
    open_auction(db, g, 1)
    log(db, "GROUP_STARTED", {"group": g.id})

def close_auction(db, a):
    if a.status != "open":
        return
    g = db.get(m.ChitGroup, a.group_id)
    members = db.query(m.Membership).filter_by(group_id=g.id).all()
    top = db.query(m.Bid).filter_by(auction_id=a.id).order_by(m.Bid.amount.desc(), m.Bid.created_at).first()
    if top:
        winner, disc = top.user_id, top.amount
    else:  # nobody bid: lucky draw among members who have not won yet
        winner, disc = random.choice([x.user_id for x in members if not x.has_won]), 0.0
    a.status, a.closed_at, a.winner_id, a.discount = "closed", datetime.utcnow(), winner, disc
    a.payout, a.commission, a.dividend = settle(g, disc)
    for x in members:
        if x.user_id == winner:
            x.has_won, x.won_month = True, a.month
        db.add(m.Dividend(group_id=g.id, user_id=x.user_id, month=a.month, amount=a.dividend))
    log(db, "AUCTION_CLOSED", {"auction": a.id, "group": g.id, "month": a.month, "winner": winner,
                               "discount": disc, "payout": a.payout, "dividend_each": a.dividend})
    db.flush()
    analyze(db, a, g)
    if a.month >= g.members_count:
        g.status = "completed"
    else:
        g.current_month = a.month + 1
        make_dues(db, g, g.current_month, a.dividend)
        open_auction(db, g, g.current_month)

def sweep(db):
    """Auto-close every auction whose time is over."""
    for a in db.query(m.Auction).filter(m.Auction.status == "open", m.Auction.closes_at <= datetime.utcnow()).all():
        close_auction(db, a)
    db.flush()

# ---------- Razorpay (real if keys exist, demo otherwise) ----------
def create_order(total, receipt):
    if RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
        import razorpay
        c = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))
        o = c.order.create({"amount": int(round(total * 100)), "currency": "INR", "receipt": receipt})
        return {"id": o["id"], "mock": False}
    return {"id": "order_mock_" + secrets.token_hex(6), "mock": True}

def verify_signature(order_id, pay_id, sig):
    if not (RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET):
        return order_id.startswith("order_mock_")
    exp = hmac.new(RAZORPAY_KEY_SECRET.encode(), f"{order_id}|{pay_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(exp, sig)