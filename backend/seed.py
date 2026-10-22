"""Run once:  python seed.py   -> creates demo users, groups and fraud scenarios."""
import random
from datetime import datetime, timedelta
from app.database import Base, engine, SessionLocal
from app import models as m, services as s
from app.security import hash_pw

Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
db = SessionLocal()
counter = [0]

def user(name, email, role="member", kyc=True):
    counter[0] += 1; i = counter[0]
    u = m.User(name=name, email=email, phone=f"98000000{i:02d}", password_hash=hash_pw("demo123"), role=role)
    if kyc:
        aad = s.make_aadhaar(str(23456780000 + i))
        u.pan, u.aadhaar_last4, u.kyc_status = f"ABCPK{1000 + i}{chr(65 + i % 26)}", aad[-4:], "verified"
        u.aadhaar_hash = f"seed{i:056d}"
    db.add(u); db.flush(); s.log(db, "KYC_VERIFIED", {"user": u.id}); return u

def group(name, org, value, users):
    g = m.ChitGroup(name=name, organizer_id=org.id, chit_value=value, members_count=len(users), monthly_amount=round(value / len(users), 2))
    db.add(g); db.flush()
    for u in users: db.add(m.Membership(group_id=g.id, user_id=u.id))
    s.log(db, "GROUP_CREATED", {"group": g.id}); db.flush(); s.start_group(db, g); db.flush(); return g

def pay_all(g, late_user=None):
    for p in db.query(m.Payment).filter_by(group_id=g.id, month=g.current_month, status="due"):
        p.status, p.paid_at, p.payment_id = "paid", datetime.utcnow(), "pay_seed"
        if late_user and p.user_id == late_user.id: p.late_fee = 20

def run_auction(g, bids, ips, early=False):
    a = db.query(m.Auction).filter_by(group_id=g.id, month=g.current_month).one()
    now = datetime.utcnow()
    a.opens_at, a.closes_at = now - timedelta(minutes=60), now + timedelta(minutes=30) if early else now
    gap = 50 / (len(bids) + 1)
    for i, (u, amt) in enumerate(bids):
        db.add(m.Bid(auction_id=a.id, user_id=u.id, amount=amt, ip=ips[u.id], created_at=a.opens_at + timedelta(minutes=gap * (i + 1))))
    db.flush(); s.close_auction(db, a); db.flush()
    if g.status == "active": pay_all(g)

admin = user("Admin", "admin@demo.com", "admin")
ravi = user("Ravi Kumar (Honest Organizer)", "ravi@demo.com", "organizer")
shady = user("Shady Finance (Suspect Organizer)", "shady@demo.com", "organizer")
mem = [user(f"Member {i}", f"member{i}@demo.com") for i in range(1, 13)]
user("New Member (no KYC)", "newbie@demo.com", kyc=False)
ips = {u.id: f"10.0.{u.id}.{random.randint(2, 200)}" for u in mem}

# Honest group: 6 members, normal competitive bidding from different IPs
A = group("Sri Lakshmi Chit", ravi, 60000, mem[:6]); pay_all(A, late_user=mem[2])
run_auction(A, [(mem[0], 4500), (mem[1], 5200), (mem[2], 6100), (mem[3], 6800), (mem[1], 7400)], ips)
run_auction(A, [(mem[4], 5000), (mem[3], 5800), (mem[5], 6900), (mem[4], 7300), (mem[3], 8100)], ips)

# Suspect organizer: two friends (same IP) bid tiny amounts and auctions are closed early
cousin, shill = mem[6], mem[7]
same = {**ips, cousin.id: "172.16.0.9", shill.id: "172.16.0.9"}
B1 = group("Quick Cash Chit 1", shady, 60000, mem[6:12]); pay_all(B1)
run_auction(B1, [(cousin, 500), (shill, 600)], same, early=True)
run_auction(B1, [(shill, 700), (cousin, 800)], same, early=True)
B2 = group("Quick Cash Chit 2", shady, 60000, [mem[6], mem[7], mem[8], mem[9], mem[10], mem[11]]); pay_all(B2)
run_auction(B2, [(cousin, 400), (shill, 550)], same, early=True)

# An open group anyone can join
m1 = m.ChitGroup(name="Diwali Savings Chit", organizer_id=ravi.id, chit_value=30000, members_count=5, monthly_amount=6000)
db.add(m1); db.commit()
print("Seeded. Log in with password demo123 ->  admin@demo.com | ravi@demo.com | shady@demo.com | member1@demo.com")