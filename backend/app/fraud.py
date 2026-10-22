import os
from collections import Counter
import joblib, numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from . import models as m

MODEL_PATH = os.path.join(os.path.dirname(__file__), "fraud_model.joblib")
# 9 features describing one auction
FEATURES = ["bidder_ratio", "n_bids", "win_disc_pct", "disc_zscore", "last_bid_gap",
            "closed_early", "winner_org_wins", "ip_share", "top2_share"]

def synth(n=3000, seed=7):
    """Synthetic training data: honest auctions vs manipulated auctions."""
    r = np.random.default_rng(seed)
    def honest(k):
        return np.c_[r.uniform(.3, .95, k), r.integers(4, 40, k), r.uniform(.08, .28, k),
                     r.normal(0, 1, k), r.uniform(.02, .6, k), (r.random(k) < .03).astype(float),
                     r.integers(0, 2, k), r.uniform(0, .15, k) * (r.random(k) < .2),
                     r.uniform(.3, .7, k)]
    def fraud(k):
        return np.c_[r.uniform(.05, .3, k), r.integers(1, 8, k), r.uniform(0, .09, k),
                     r.normal(-2, 1, k), r.uniform(0, .05, k), (r.random(k) < .7).astype(float),
                     r.integers(2, 6, k), r.uniform(.3, 1, k), r.uniform(.8, 1, k)]
    Xh, Xf = honest(n), fraud(n // 8)
    return np.vstack([Xh, Xf]), np.r_[np.zeros(len(Xh)), np.ones(len(Xf))], Xh

def train():
    X, y, Xh = synth()
    models = {"iso": IsolationForest(n_estimators=150, contamination=0.05, random_state=1).fit(Xh),
              "rf": RandomForestClassifier(n_estimators=150, class_weight="balanced",
                                           random_state=1).fit(X, y)}
    joblib.dump(models, MODEL_PATH)
    return models

_cache = None
def get_models():
    global _cache
    if _cache is None:
        _cache = joblib.load(MODEL_PATH) if os.path.exists(MODEL_PATH) else train()
    return _cache

def extract(db, a, g):
    bids = db.query(m.Bid).filter_by(auction_id=a.id).order_by(m.Bid.created_at).all()
    eligible = max(1, g.members_count - (a.month - 1))
    bidders = [b.user_id for b in bids]
    win_pct = a.discount / g.chit_value
    prev = [x.discount / g.chit_value for x in db.query(m.Auction).filter(
        m.Auction.group_id == g.id, m.Auction.status == "closed", m.Auction.id != a.id)]
    z = 0.0 if len(prev) < 2 else (win_pct - np.mean(prev)) / max(np.std(prev), .02)
    window = max(1.0, (a.closes_at - a.opens_at).total_seconds())
    gap = max(0.0, min(1.0, (a.closes_at - bids[-1].created_at).total_seconds() / window)) if bids else 1.0
    early = 1.0 if a.closed_at and (a.closes_at - a.closed_at).total_seconds() > .1 * window else 0.0
    gids = [x.id for x in db.query(m.ChitGroup).filter_by(organizer_id=g.organizer_id)]
    wow = db.query(m.Auction).filter(m.Auction.group_id.in_(gids), m.Auction.winner_id == a.winner_id,
                                     m.Auction.status == "closed", m.Auction.id != a.id).count()
    by_ip = {}
    for b in bids:
        by_ip.setdefault(b.ip, set()).add(b.user_id)
    shared = {u for s in by_ip.values() if len(s) > 1 for u in s}
    ip_share = len(shared) / max(1, len(set(bidders)))
    top2 = sum(v for _, v in Counter(bidders).most_common(2)) / max(1, len(bids))
    return [len(set(bidders)) / eligible, len(bids), win_pct, float(z), gap, early, wow, ip_share, top2]

def analyze(db, a, g):
    """Scores a closed auction, stores risk, and raises an alert if suspicious."""
    if not a.winner_id or db.query(m.Bid).filter_by(auction_id=a.id).count() == 0:
        return None
    x = extract(db, a, g)
    mod = get_models()
    xa = np.array([x])
    p_fraud = float(mod["rf"].predict_proba(xa)[0][1])
    anomaly = max(0.0, min(1.0, (float(-mod["iso"].score_samples(xa)[0]) - .4) / .3))
    why = []
    if x[5]: why.append("Organizer closed the auction long before its scheduled end")
    if x[6] >= 2: why.append(f"Winner already won {int(x[6])} other auctions run by this organizer")
    if x[7] > .3: why.append("Several bidders use the same IP address (possible fake accounts)")
    if x[8] > .85 and x[1] >= 2: why.append("Only two bidders account for nearly all bids (bid ring)")
    if x[0] < .25: why.append("Very low participation from eligible members")
    if x[3] < -1.5: why.append("Winning discount far below this group's usual level")
    if x[4] < .03 and x[1] > 2: why.append("Winning bid placed in the final seconds")
    risk = round(100 * (.6 * p_fraud + .25 * anomaly + .15 * min(1, len(why) / 4)), 1)
    a.risk = risk
    sev = "high" if risk >= 60 else "medium" if risk >= 35 else "low"
    if sev != "low":
        db.add(m.FraudAlert(group_id=g.id, auction_id=a.id, organizer_id=g.organizer_id,
                            kind="Auction manipulation", severity=sev, risk=risk,
                            details="; ".join(why) or "Statistical anomaly detected by ML model"))
    return risk