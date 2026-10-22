import csv, hashlib, io, re
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import or_
from . import models as m, services as s
from .config import SECRET_KEY, RAZORPAY_KEY_ID
from .database import get_db
from .security import hash_pw, check_pw, make_token, current_user, need

router = APIRouter(prefix="/api")
iso = lambda d: d.isoformat() + "Z" if d else None
inr = lambda x: f"₹{x:,.0f}"

class Reg(BaseModel): name: str; email: str; phone: str = ""; password: str; role: str = "member"
class KycIn(BaseModel): pan: str; aadhaar: str
class GroupIn(BaseModel): name: str; chit_value: float; members_count: int; max_discount_pct: float = 30; commission_pct: float = 5
class BidIn(BaseModel): amount: float
class VerifyIn(BaseModel): razorpay_order_id: str; razorpay_payment_id: str; razorpay_signature: str

# ---------- live auction rooms ----------
class Hub:
    def __init__(self): self.rooms = {}
    async def join(self, aid, ws): await ws.accept(); self.rooms.setdefault(aid, set()).add(ws)
    def leave(self, aid, ws): self.rooms.get(aid, set()).discard(ws)
    async def send(self, aid, msg):
        for ws in list(self.rooms.get(aid, ())):
            try: await ws.send_json(msg)
            except Exception: self.leave(aid, ws)
hub = Hub()

@router.websocket("/ws/auctions/{aid}")
async def ws_auction(ws: WebSocket, aid: int):
    await hub.join(aid, ws)
    try:
        while True: await ws.receive_text()
    except WebSocketDisconnect:
        hub.leave(aid, ws)

# ---------- auth & profile ----------
def me_view(u, db):
    sc = s.credit_score(db, u.id)
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "kyc_status": u.kyc_status,
            "aadhaar_last4": u.aadhaar_last4, "credit_score": sc, "credit_label": s.credit_label(sc)}

@router.post("/auth/register")
def register(b: Reg, db=Depends(get_db)):
    if b.role not in ("member", "organizer"): raise HTTPException(400, "Role must be member or organizer")
    if len(b.password) < 6: raise HTTPException(400, "Password needs at least 6 characters")
    email = b.email.lower().strip()
    if db.query(m.User).filter_by(email=email).first(): raise HTTPException(409, "Email already registered")
    u = m.User(name=b.name, email=email, phone=b.phone, password_hash=hash_pw(b.password), role=b.role)
    db.add(u); db.flush()
    s.log(db, "USER_REGISTERED", {"user": u.id, "role": u.role}); db.commit()
    return {"access_token": make_token(u.id)}

@router.post("/auth/login")
def login(f: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    u = db.query(m.User).filter_by(email=f.username.lower().strip()).first()
    if not u or not check_pw(f.password, u.password_hash): raise HTTPException(401, "Wrong email or password")
    return {"access_token": make_token(u.id)}

@router.get("/me")
def me(u=Depends(current_user), db=Depends(get_db)): return me_view(u, db)

@router.post("/kyc")
def kyc(b: KycIn, u=Depends(current_user), db=Depends(get_db)):
    pan, aad = b.pan.upper().strip(), b.aadhaar.replace(" ", "")
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan): raise HTTPException(400, "PAN format is invalid (example: ABCDE1234F)")
    if not re.fullmatch(r"[2-9][0-9]{11}", aad) or not s.verhoeff_ok(aad): raise HTTPException(400, "Aadhaar number failed checksum validation")
    ah = hashlib.sha256((SECRET_KEY + aad).encode()).hexdigest()
    dup = db.query(m.User).filter(m.User.id != u.id, or_(m.User.pan == pan, m.User.aadhaar_hash == ah)).first()
    if dup:
        db.add(m.FraudAlert(kind="Duplicate identity", severity="high", risk=90,
                            details=f"User {u.id} tried to use a PAN/Aadhaar already linked to user {dup.id}"))
        db.commit()
        raise HTTPException(409, "This identity is already linked to another account")
    u.pan, u.aadhaar_hash, u.aadhaar_last4, u.kyc_status = pan, ah, aad[-4:], "verified"
    s.log(db, "KYC_VERIFIED", {"user": u.id}); db.commit()
    return me_view(u, db)

# ---------- groups ----------
def scope_gids(u, db):
    q = db.query(m.ChitGroup)
    if u.role == "organizer": q = q.filter(m.ChitGroup.organizer_id == u.id)
    return [g.id for g in q]

def gview(g, db, uid):
    n = db.query(m.Membership).filter_by(group_id=g.id).count()
    return {"id": g.id, "name": g.name, "organizer": db.get(m.User, g.organizer_id).name, "chit_value": g.chit_value,
            "members_count": g.members_count, "joined": n, "monthly_amount": g.monthly_amount,
            "max_discount_pct": g.max_discount_pct, "commission_pct": g.commission_pct, "status": g.status,
            "current_month": g.current_month, "organizer_id": g.organizer_id,
            "is_member": db.query(m.Membership).filter_by(group_id=g.id, user_id=uid).first() is not None}

@router.get("/groups")
def groups(u=Depends(current_user), db=Depends(get_db)):
    return [gview(g, db, u.id) for g in db.query(m.ChitGroup).order_by(m.ChitGroup.id.desc())]

@router.post("/groups")
def create_group(b: GroupIn, u=Depends(need("organizer", "admin")), db=Depends(get_db)):
    if u.kyc_status != "verified": raise HTTPException(403, "Complete KYC before creating a group")
    if not (3 <= b.members_count <= 50) or b.chit_value < 1000: raise HTTPException(400, "Need 3-50 members and value of at least ₹1000")
    if not (0 < b.max_discount_pct <= 40) or not (0 <= b.commission_pct <= 5): raise HTTPException(400, "Max discount is 40% and commission is 5% by regulation")
    g = m.ChitGroup(name=b.name, organizer_id=u.id, chit_value=b.chit_value, members_count=b.members_count,
                    monthly_amount=round(b.chit_value / b.members_count, 2),
                    max_discount_pct=b.max_discount_pct, commission_pct=b.commission_pct)
    db.add(g); db.flush()
    s.log(db, "GROUP_CREATED", {"group": g.id, "organizer": u.id, "value": g.chit_value}); db.commit()
    return gview(g, db, u.id)

@router.post("/groups/{gid}/join")
def join(gid: int, u=Depends(need("member")), db=Depends(get_db)):
    g = db.get(m.ChitGroup, gid)
    if not g: raise HTTPException(404, "Group not found")
    if u.kyc_status != "verified": raise HTTPException(403, "Complete KYC before joining")
    if s.credit_score(db, u.id) < 450: raise HTTPException(403, "Credit score too low to join a new group")
    if g.status != "open": raise HTTPException(400, "This group has already started")
    if db.query(m.Membership).filter_by(group_id=gid, user_id=u.id).first(): raise HTTPException(409, "Already a member")
    if db.query(m.Membership).filter_by(group_id=gid).count() >= g.members_count: raise HTTPException(400, "Group is full")
    db.add(m.Membership(group_id=gid, user_id=u.id))
    s.log(db, "MEMBER_JOINED", {"group": gid, "user": u.id}); db.commit()
    return {"ok": True}

@router.post("/groups/{gid}/start")
def start(gid: int, u=Depends(need("organizer", "admin")), db=Depends(get_db)):
    g = db.get(m.ChitGroup, gid)
    if not g or (u.role != "admin" and g.organizer_id != u.id): raise HTTPException(403, "Not your group")
    if g.status != "open" or db.query(m.Membership).filter_by(group_id=gid).count() != g.members_count:
        raise HTTPException(400, "Group must be full and not yet started")
    s.start_group(db, g); db.commit()
    return {"ok": True}

@router.get("/groups/{gid}")
def group_detail(gid: int, u=Depends(current_user), db=Depends(get_db)):
    s.sweep(db); db.commit()
    g = db.get(m.ChitGroup, gid)
    if not g: raise HTTPException(404, "Group not found")
    members = [{"name": us.name, "has_won": ms.has_won, "won_month": ms.won_month,
                "credit": s.credit_label(s.credit_score(db, us.id))}
               for ms, us in db.query(m.Membership, m.User).join(m.User, m.User.id == m.Membership.user_id).filter(m.Membership.group_id == gid)]
    auctions = []
    for a in db.query(m.Auction).filter_by(group_id=gid).order_by(m.Auction.month):
        w = db.get(m.User, a.winner_id) if a.winner_id else None
        auctions.append({"id": a.id, "month": a.month, "status": a.status, "closes_at": iso(a.closes_at),
                         "winner": w.name if w else None, "discount": a.discount, "payout": a.payout,
                         "dividend": a.dividend, "risk": a.risk if u.role != "member" else None})
    return {**gview(g, db, u.id), "members": members, "auctions": auctions}

# ---------- auctions ----------
def bid_block(db, a, g, u):
    """Returns the reason a user can't bid, or None."""
    if a.status != "open" or a.closes_at <= datetime.utcnow(): return "This auction is closed"
    ms = db.query(m.Membership).filter_by(group_id=g.id, user_id=u.id).first()
    if not ms: return "Only members of this group can bid"
    if ms.has_won: return "You already won a month in this group"
    paid = db.query(m.Payment).filter_by(group_id=g.id, user_id=u.id, month=a.month, status="paid").first()
    if not paid: return "Pay this month's contribution before bidding"
    return None

@router.get("/auctions/{aid}")
def auction_get(aid: int, u=Depends(current_user), db=Depends(get_db)):
    s.sweep(db); db.commit()
    a = db.get(m.Auction, aid)
    if not a: raise HTTPException(404, "Auction not found")
    g = db.get(m.ChitGroup, a.group_id)
    bids = db.query(m.Bid).filter_by(auction_id=aid).order_by(m.Bid.created_at).all()
    def who(b):
        if b.user_id == u.id: return "You"
        return db.get(m.User, b.user_id).name if u.role != "member" else f"Member #{b.user_id}"
    w = db.get(m.User, a.winner_id) if a.winner_id else None
    return {"id": a.id, "group_id": g.id, "group": g.name, "month": a.month, "status": a.status,
            "closes_at": iso(a.closes_at), "server_time": iso(datetime.utcnow()),
            "max_discount": g.chit_value * g.max_discount_pct / 100, "min_increment": g.chit_value * .005,
            "highest": max([b.amount for b in bids], default=0), "chit_value": g.chit_value,
            "bids": [{"who": who(b), "amount": b.amount, "at": iso(b.created_at)} for b in bids],
            "block_reason": bid_block(db, a, g, u), "can_close": u.role == "admin" or g.organizer_id == u.id,
            "winner": w.name if w else None, "payout": a.payout, "dividend": a.dividend}

@router.post("/auctions/{aid}/bid")
async def place_bid(aid: int, b: BidIn, req: Request, u=Depends(current_user), db=Depends(get_db)):
    a = db.get(m.Auction, aid)
    if not a: raise HTTPException(404, "Auction not found")
    g = db.get(m.ChitGroup, a.group_id)
    reason = bid_block(db, a, g, u)
    if reason: raise HTTPException(403, reason)
    top = db.query(m.Bid).filter_by(auction_id=aid).order_by(m.Bid.amount.desc()).first()
    high, cap, step = (top.amount if top else 0), g.chit_value * g.max_discount_pct / 100, g.chit_value * .005
    if b.amount > cap: raise HTTPException(400, f"Maximum allowed discount is {inr(cap)}")
    if b.amount < high + step: raise HTTPException(400, f"Bid at least {inr(high + step)}")
    now = datetime.utcnow()
    if (a.closes_at - now).total_seconds() < 60: a.closes_at = now + timedelta(seconds=60)  # anti-sniping
    ip = req.headers.get("x-forwarded-for") or (req.client.host if req.client else "unknown")
    db.add(m.Bid(auction_id=aid, user_id=u.id, amount=b.amount, ip=ip))
    s.log(db, "BID_PLACED", {"auction": aid, "user": u.id, "amount": b.amount}); db.commit()
    await hub.send(aid, {"type": "bid"})
    return {"ok": True}

@router.post("/auctions/{aid}/close")
async def close(aid: int, u=Depends(need("organizer", "admin")), db=Depends(get_db)):
    a = db.get(m.Auction, aid)
    g = db.get(m.ChitGroup, a.group_id) if a else None
    if not g or (u.role != "admin" and g.organizer_id != u.id): raise HTTPException(403, "Not your group")
    s.close_auction(db, a); db.commit()
    await hub.send(aid, {"type": "closed"})
    return {"ok": True}

# ---------- payments ----------
@router.get("/payments/my")
def my_payments(u=Depends(current_user), db=Depends(get_db)):
    now, out = datetime.utcnow(), []
    for p, g in db.query(m.Payment, m.ChitGroup).join(m.ChitGroup, m.ChitGroup.id == m.Payment.group_id).filter(m.Payment.user_id == u.id).order_by(m.Payment.due_date.desc()):
        late = p.late_fee if p.status == "paid" else s.late_fee(p.amount, p.due_date, now)
        out.append({"id": p.id, "group": g.name, "month": p.month, "amount": p.amount, "late_fee": late,
                    "status": p.status, "due_date": iso(p.due_date), "paid_at": iso(p.paid_at)})
    return out

@router.post("/payments/{pid}/order")
def pay_order(pid: int, u=Depends(current_user), db=Depends(get_db)):
    p = db.get(m.Payment, pid)
    if not p or p.user_id != u.id or p.status == "paid": raise HTTPException(400, "Nothing to pay")
    p.late_fee = s.late_fee(p.amount, p.due_date, datetime.utcnow())
    total = round(p.amount + p.late_fee, 2)
    o = s.create_order(total, f"pay_{p.id}")
    p.order_id = o["id"]; db.commit()
    return {"order_id": o["id"], "amount": int(round(total * 100)), "key": RAZORPAY_KEY_ID, "mock": o["mock"]}

@router.post("/payments/{pid}/verify")
def pay_verify(pid: int, b: VerifyIn, u=Depends(current_user), db=Depends(get_db)):
    p = db.get(m.Payment, pid)
    if not p or p.user_id != u.id or p.order_id != b.razorpay_order_id: raise HTTPException(400, "Order mismatch")
    if not s.verify_signature(b.razorpay_order_id, b.razorpay_payment_id, b.razorpay_signature):
        raise HTTPException(400, "Payment signature invalid")
    p.status, p.payment_id, p.paid_at = "paid", b.razorpay_payment_id, datetime.utcnow()
    s.log(db, "PAYMENT_PAID", {"payment": p.id, "user": u.id, "amount": p.amount, "late_fee": p.late_fee}); db.commit()
    return {"ok": True}

# ---------- dashboard ----------
@router.get("/dashboard")
def dashboard(u=Depends(current_user), db=Depends(get_db)):
    s.sweep(db); db.commit()
    now = datetime.utcnow()
    if u.role == "member":
        pays = db.query(m.Payment).filter_by(user_id=u.id).all()
        paid = sum(p.amount + p.late_fee for p in pays if p.status == "paid")
        due = sum(p.amount for p in pays if p.status != "paid")
        divs = sum(d.amount for d in db.query(m.Dividend).filter_by(user_id=u.id))
        won = sum(a.payout for a in db.query(m.Auction).filter_by(winner_id=u.id))
        nxt = min((p for p in pays if p.status != "paid"), key=lambda p: p.due_date, default=None)
        sc = s.credit_score(db, u.id)
        cards = [("Total paid", inr(paid)), ("Pending dues", inr(due)), ("Dividends earned", inr(divs)),
                 ("Prize money received", inr(won)), ("Credit score", f"{sc} ({s.credit_label(sc)})"),
                 ("Next due", nxt.due_date.strftime("%d %b %Y") if nxt else "Nothing due")]
    else:
        gids = scope_gids(u, db)
        pays = db.query(m.Payment).filter(m.Payment.group_id.in_(gids)).all()
        collected = sum(p.amount + p.late_fee for p in pays if p.status == "paid")
        total = sum(p.amount for p in pays) or 1
        alerts = db.query(m.FraudAlert).filter(m.FraudAlert.status == "open", or_(m.FraudAlert.group_id.in_(gids), m.FraudAlert.group_id.is_(None) if u.role == "admin" else False)).count()
        cards = [("Groups", str(len(gids))), ("Enrolled members", str(db.query(m.Membership).filter(m.Membership.group_id.in_(gids)).count())),
                 ("Collected", inr(collected)), ("Collection efficiency", f"{round(100 * sum(p.amount for p in pays if p.status == 'paid') / total)}%"),
                 ("Open fraud alerts", str(alerts))]
        if u.role == "admin": cards.insert(0, ("Registered users", str(db.query(m.User).count())))
    by = {}
    for p in pays:
        r = by.setdefault(p.month, {"month": f"Month {p.month}", "paid": 0, "due": 0})
        r["paid" if p.status == "paid" else "due"] += p.amount
    return {"cards": [{"label": a, "value": b} for a, b in cards], "series": [by[k] for k in sorted(by)]}

# ---------- fraud, ledger, reports ----------
@router.get("/fraud/overview")
def fraud_overview(u=Depends(need("admin", "organizer")), db=Depends(get_db)):
    gids = scope_gids(u, db)
    cond = or_(m.FraudAlert.group_id.in_(gids), m.FraudAlert.group_id.is_(None)) if u.role == "admin" else m.FraudAlert.group_id.in_(gids)
    alerts = [{"id": x.id, "kind": x.kind, "severity": x.severity, "risk": x.risk, "details": x.details, "status": x.status,
               "group": (db.get(m.ChitGroup, x.group_id).name if x.group_id else "-"), "at": iso(x.created_at)}
              for x in db.query(m.FraudAlert).filter(cond).order_by(m.FraudAlert.id.desc())]
    autos = db.query(m.Auction, m.ChitGroup).join(m.ChitGroup, m.ChitGroup.id == m.Auction.group_id).filter(m.Auction.status == "closed", m.Auction.group_id.in_(gids)).all()
    series = [{"label": f"{g.name[:10]} M{a.month}", "risk": a.risk} for a, g in autos]
    orgs = {}
    for a, g in autos: orgs.setdefault(g.organizer_id, []).append(a.risk)
    organizers = [{"name": db.get(m.User, k).name, "avg_risk": round(sum(v) / len(v), 1), "auctions": len(v),
                   "alerts": db.query(m.FraudAlert).filter_by(organizer_id=k).count()} for k, v in orgs.items()]
    return {"alerts": alerts, "series": series, "organizers": sorted(organizers, key=lambda o: -o["avg_risk"])}

@router.post("/fraud/alerts/{aid}/resolve")
def resolve(aid: int, u=Depends(need("admin", "organizer")), db=Depends(get_db)):
    x = db.get(m.FraudAlert, aid)
    if not x: raise HTTPException(404, "Alert not found")
    x.status = "resolved"; db.commit()
    return {"ok": True}

@router.get("/ledger")
def ledger(u=Depends(current_user), db=Depends(get_db)):
    return [{"id": e.id, "event": e.event, "payload": e.payload, "hash": e.hash, "prev": e.prev_hash, "at": iso(e.created_at)}
            for e in db.query(m.Ledger).order_by(m.Ledger.id.desc()).limit(100)]

@router.get("/ledger/verify")
def ledger_verify(u=Depends(current_user), db=Depends(get_db)): return s.verify_chain(db)

@router.get("/reports/group/{gid}/csv")
def group_csv(gid: int, u=Depends(need("admin", "organizer")), db=Depends(get_db)):
    g = db.get(m.ChitGroup, gid)
    if not g or (u.role != "admin" and g.organizer_id != u.id): raise HTTPException(403, "Not your group")
    divs = {(d.user_id, d.month): d.amount for d in db.query(m.Dividend).filter_by(group_id=gid)}
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["Member", "Month", "Amount", "Late fee", "Status", "Paid at", "Dividend credited"])
    for p, us in db.query(m.Payment, m.User).join(m.User, m.User.id == m.Payment.user_id).filter(m.Payment.group_id == gid).order_by(m.Payment.month):
        w.writerow([us.name, p.month, p.amount, p.late_fee, p.status, p.paid_at or "", divs.get((p.user_id, p.month), 0)])
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=group_{gid}_statement.csv"})

@router.get("/reports/compliance")
def compliance(u=Depends(need("admin", "organizer")), db=Depends(get_db)):
    rows = []
    for gid in scope_gids(u, db):
        g = db.get(m.ChitGroup, gid)
        pays = db.query(m.Payment).filter_by(group_id=gid).all()
        closed = db.query(m.Auction).filter_by(group_id=gid, status="closed").all()
        rows.append({"group": g.name, "status": g.status, "chit_value": g.chit_value,
                     "collected": sum(p.amount + p.late_fee for p in pays if p.status == "paid"),
                     "outstanding": sum(p.amount for p in pays if p.status != "paid"),
                     "auctions_closed": len(closed), "avg_discount": round(sum(a.discount for a in closed) / len(closed), 2) if closed else 0,
                     "max_risk": max([a.risk for a in closed], default=0),
                     "open_alerts": db.query(m.FraudAlert).filter_by(group_id=gid, status="open").count()})
    return {"generated_at": iso(datetime.utcnow()), "ledger": s.verify_chain(db), "groups": rows}