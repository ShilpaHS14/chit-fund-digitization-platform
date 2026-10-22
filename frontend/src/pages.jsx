import { useContext, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { BarChart, Bar, XAxis, YAxis, Tooltip, Legend, ResponsiveContainer, LineChart, Line, Cell } from "recharts";
import { api, download, inr, WS } from "./api";
import { Auth } from "./auth";

const Err = ({ t }) => (t ? <p className="err">{t}</p> : null);
const Loading = () => <p className="muted">Loading…</p>;

/* ---------------- Login / Register ---------------- */
export function Login() {
  const { setUser } = useContext(Auth);
  const [mode, setMode] = useState("login");
  const [f, setF] = useState({ name: "", email: "", phone: "", password: "", role: "member" });
  const [err, setErr] = useState("");
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  async function go(e) {
    e.preventDefault(); setErr("");
    try {
      const r = mode === "login"
        ? await api("/auth/login", { method: "POST", form: { username: f.email, password: f.password } })
        : await api("/auth/register", { method: "POST", body: f });
      localStorage.setItem("token", r.access_token);
      setUser(await api("/me"));
    } catch (x) { setErr(x.message); }
  }
  return (
    <div className="login">
      <div className="login-hero">
        <h1>Every rupee in the chit, on the record.</h1>
        <p>Digital onboarding, transparent auctions and machine-learning checks that catch rigged bidding.</p>
      </div>
      <form onSubmit={go} className="panel">
        <h2>{mode === "login" ? "Log in" : "Create account"}</h2>
        {mode === "register" && <>
          <input placeholder="Full name" value={f.name} onChange={set("name")} required />
          <input placeholder="Phone" value={f.phone} onChange={set("phone")} />
          <select value={f.role} onChange={set("role")}>
            <option value="member">I want to join chits (member)</option>
            <option value="organizer">I run chit groups (organizer)</option>
          </select></>}
        <input type="email" placeholder="Email" value={f.email} onChange={set("email")} required />
        <input type="password" placeholder="Password" value={f.password} onChange={set("password")} required />
        <Err t={err} />
        <button className="primary">{mode === "login" ? "Log in" : "Register"}</button>
        <button type="button" className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "New here? Create an account" : "Have an account? Log in"}
        </button>
        {mode === "login" && <p className="muted">Demo: member1@demo.com / ravi@demo.com / shady@demo.com / admin@demo.com — password demo123</p>}
      </form>
    </div>
  );
}

/* ---------------- Dashboard ---------------- */
export function Dashboard() {
  const [d, setD] = useState(null);
  useEffect(() => { api("/dashboard").then(setD); }, []);
  if (!d) return <Loading />;
  return (
    <>
      <h1>Dashboard</h1>
      <div className="cards">{d.cards.map((c) => <div className="stat" key={c.label}><span>{c.label}</span><b>{c.value}</b></div>)}</div>
      <section className="panel">
        <h2>Contributions by month</h2>
        {d.series.length === 0 ? <p className="muted">No contributions yet. Join a chit group to get started.</p> :
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={d.series}><XAxis dataKey="month" /><YAxis /><Tooltip /><Legend />
              <Bar dataKey="paid" name="Paid" fill="#0e5e4c" /><Bar dataKey="due" name="Pending" fill="#a87b1e" />
            </BarChart>
          </ResponsiveContainer>}
      </section>
    </>
  );
}

/* ---------------- Groups ---------------- */
export function Groups() {
  const { user } = useContext(Auth);
  const [list, setList] = useState(null);
  const [f, setF] = useState({ name: "", chit_value: 100000, members_count: 10, max_discount_pct: 30, commission_pct: 5 });
  const [err, setErr] = useState("");
  const load = () => api("/groups").then(setList);
  useEffect(() => { load(); }, []);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "number" ? +e.target.value : e.target.value });
  async function create(e) {
    e.preventDefault(); setErr("");
    try { await api("/groups", { method: "POST", body: f }); load(); } catch (x) { setErr(x.message); }
  }
  async function join(id) {
    setErr("");
    try { await api(`/groups/${id}/join`, { method: "POST" }); load(); } catch (x) { setErr(x.message); }
  }
  if (!list) return <Loading />;
  return (
    <>
      <h1>Chit groups</h1>
      <Err t={err} />
      {user.role !== "member" && (
        <form onSubmit={create} className="panel row">
          <input placeholder="Group name" value={f.name} onChange={set("name")} required />
          <input type="number" title="Chit value" value={f.chit_value} onChange={set("chit_value")} />
          <input type="number" title="Members (= months)" value={f.members_count} onChange={set("members_count")} />
          <input type="number" title="Max discount %" value={f.max_discount_pct} onChange={set("max_discount_pct")} />
          <input type="number" title="Commission %" value={f.commission_pct} onChange={set("commission_pct")} />
          <button className="primary">Create group</button>
        </form>)}
      <div className="grid">
        {list.map((g) => (
          <div className="panel" key={g.id}>
            <h3><Link to={`/groups/${g.id}`}>{g.name}</Link></h3>
            <p>{inr(g.chit_value)} chit · {inr(g.monthly_amount)}/month · {g.members_count} months</p>
            <p className="muted">{g.organizer} · {g.joined}/{g.members_count} joined · {g.status}{g.status === "active" ? ` (month ${g.current_month})` : ""}</p>
            {user.role === "member" && g.status === "open" && !g.is_member && <button className="primary" onClick={() => join(g.id)}>Join group</button>}
            {g.is_member && <span className="tag">You are a member</span>}
          </div>))}
      </div>
    </>
  );
}

export function GroupDetail() {
  const { id } = useParams();
  const { user } = useContext(Auth);
  const [g, setG] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api(`/groups/${id}`).then(setG);
  useEffect(() => { load(); }, [id]);
  if (!g) return <Loading />;
  const mine = user.role === "admin" || g.organizer_id === user.id;
  async function start() { try { await api(`/groups/${id}/start`, { method: "POST" }); load(); } catch (x) { setErr(x.message); } }
  return (
    <>
      <h1>{g.name}</h1>
      <p>{inr(g.chit_value)} · {inr(g.monthly_amount)}/month · max discount {g.max_discount_pct}% · commission {g.commission_pct}% · {g.status}</p>
      <Err t={err} />
      {mine && g.status === "open" && g.joined === g.members_count && <button className="primary" onClick={start}>Start chit & open month 1 auction</button>}
      {mine && <button onClick={() => download(`/reports/group/${id}/csv`, `group_${id}_statement.csv`)}>Download statement (CSV)</button>}
      <section className="panel"><h2>Auctions</h2>
        <table><thead><tr><th>Month</th><th>Status</th><th>Winner</th><th>Discount</th><th>Payout</th><th>Dividend each</th>{user.role !== "member" && <th>Fraud risk</th>}<th /></tr></thead>
          <tbody>{g.auctions.map((a) => (
            <tr key={a.id}><td>{a.month}</td><td>{a.status}</td><td>{a.winner || "-"}</td><td>{inr(a.discount)}</td><td>{inr(a.payout)}</td><td>{inr(a.dividend)}</td>
              {user.role !== "member" && <td><Risk v={a.risk} /></td>}
              <td><Link to={`/auction/${a.id}`}>{a.status === "open" ? "Enter auction room" : "View"}</Link></td></tr>))}
          </tbody></table>
      </section>
      <section className="panel"><h2>Members ({g.joined}/{g.members_count})</h2>
        <table><thead><tr><th>Name</th><th>Credit</th><th>Prize taken</th></tr></thead>
          <tbody>{g.members.map((x, i) => <tr key={i}><td>{x.name}</td><td>{x.credit}</td><td>{x.has_won ? `Month ${x.won_month}` : "Not yet"}</td></tr>)}</tbody></table>
      </section>
    </>
  );
}

const Risk = ({ v }) => <span className={"risk " + (v >= 60 ? "high" : v >= 35 ? "med" : "low")}>{v}</span>;

/* ---------------- Live auction room ---------------- */
export function Auction() {
  const { id } = useParams();
  const [a, setA] = useState(null);
  const [amt, setAmt] = useState("");
  const [msg, setMsg] = useState({ t: "", bad: false });
  const [left, setLeft] = useState(0);
  const load = () => api(`/auctions/${id}`).then((x) => {
    setA(x); setLeft(Math.max(0, (new Date(x.closes_at) - new Date(x.server_time)) / 1000));
  });
  useEffect(() => {
    load();
    const ws = new WebSocket(`${WS}/ws/auctions/${id}`);
    ws.onmessage = load;
    const poll = setInterval(load, 10000);
    const tick = setInterval(() => setLeft((l) => Math.max(0, l - 1)), 1000);
    return () => { ws.close(); clearInterval(poll); clearInterval(tick); };
  }, [id]);
  useEffect(() => { if (a && a.status === "open" && left === 0) setTimeout(load, 1500); }, [left]);
  if (!a) return <Loading />;
  async function bid(e) {
    e.preventDefault();
    try { await api(`/auctions/${id}/bid`, { method: "POST", body: { amount: +amt } }); setMsg({ t: "Bid placed", bad: false }); setAmt(""); load(); }
    catch (x) { setMsg({ t: x.message, bad: true }); }
  }
  async function closeNow() { try { await api(`/auctions/${id}/close`, { method: "POST" }); load(); } catch (x) { setMsg({ t: x.message, bad: true }); } }
  const mm = String(Math.floor(left / 60)).padStart(2, "0"), ss = String(Math.floor(left % 60)).padStart(2, "0");
  return (
    <>
      <h1>{a.group} · Month {a.month}</h1>
      <div className="cards">
        <div className="stat"><span>Highest discount</span><b>{inr(a.highest)}</b></div>
        <div className="stat"><span>{a.status === "open" ? "Time left" : "Status"}</span><b>{a.status === "open" ? `${mm}:${ss}` : "Closed"}</b></div>
        <div className="stat"><span>Discount limit</span><b>{inr(a.max_discount)}</b></div>
      </div>
      {a.status === "closed" && <div className="panel"><h2>Result</h2><p>{a.winner} wins {inr(a.payout)}. Every member receives {inr(a.dividend)} dividend.</p></div>}
      {a.status === "open" && (
        <form onSubmit={bid} className="panel row">
          <input type="number" placeholder={`Discount in ₹ (min ${inr(a.highest + a.min_increment)})`} value={amt} onChange={(e) => setAmt(e.target.value)} disabled={!!a.block_reason} />
          <button className="primary" disabled={!!a.block_reason}>Place bid</button>
          {a.can_close && <button type="button" onClick={closeNow}>Close auction now</button>}
          {a.block_reason && <p className="muted">{a.block_reason}</p>}
          <Err t={msg.bad ? msg.t : ""} />{!msg.bad && msg.t && <p className="ok">{msg.t}</p>}
        </form>)}
      <section className="panel"><h2>Bid history</h2>
        {a.bids.length === 0 ? <p className="muted">No bids yet.</p> : <>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={a.bids.map((b, i) => ({ n: i + 1, amount: b.amount }))}><XAxis dataKey="n" /><YAxis /><Tooltip /><Line dataKey="amount" stroke="#0e5e4c" strokeWidth={2} /></LineChart>
          </ResponsiveContainer>
          <table><tbody>{[...a.bids].reverse().map((b, i) => <tr key={i}><td>{b.who}</td><td>{inr(b.amount)}</td><td>{new Date(b.at).toLocaleTimeString()}</td></tr>)}</tbody></table></>}
      </section>
    </>
  );
}

/* ---------------- Payments (Razorpay) ---------------- */
const loadRazorpay = () => new Promise((res) => {
  if (window.Razorpay) return res();
  const s = document.createElement("script"); s.src = "https://checkout.razorpay.com/v1/checkout.js"; s.onload = res; document.body.appendChild(s);
});

export function Payments() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api("/payments/my").then(setRows);
  useEffect(() => { load(); }, []);
  async function pay(p) {
    setErr("");
    try {
      const o = await api(`/payments/${p.id}/order`, { method: "POST" });
      const verify = (r) => api(`/payments/${p.id}/verify`, { method: "POST", body: r }).then(load);
      if (o.mock) {
        if (confirm("Demo mode (no Razorpay keys). Simulate a successful payment?"))
          await verify({ razorpay_order_id: o.order_id, razorpay_payment_id: "pay_mock_" + Date.now(), razorpay_signature: "mock" });
        return;
      }
      await loadRazorpay();
      new window.Razorpay({ key: o.key, amount: o.amount, currency: "INR", order_id: o.order_id, name: "ChitTrust",
        handler: (r) => verify(r) }).open();
    } catch (x) { setErr(x.message); }
  }
  if (!rows) return <Loading />;
  return (
    <>
      <h1>My payments</h1><Err t={err} />
      <section className="panel">
        {rows.length === 0 ? <p className="muted">No dues yet. Dues appear once a chit group you joined starts.</p> :
          <table><thead><tr><th>Group</th><th>Month</th><th>Amount</th><th>Late fee</th><th>Due</th><th>Status</th><th /></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.id}><td>{p.group}</td><td>{p.month}</td><td>{inr(p.amount)}</td><td>{inr(p.late_fee)}</td>
                <td>{new Date(p.due_date).toLocaleDateString()}</td><td><span className={"tag " + p.status}>{p.status}</span></td>
                <td>{p.status !== "paid" && <button className="primary" onClick={() => pay(p)}>Pay {inr(p.amount + p.late_fee)}</button>}</td></tr>))}
            </tbody></table>}
      </section>
    </>
  );
}

/* ---------------- KYC ---------------- */
export function Kyc() {
  const { user, refresh } = useContext(Auth);
  const [f, setF] = useState({ pan: "", aadhaar: "" });
  const [err, setErr] = useState("");
  async function submit(e) {
    e.preventDefault(); setErr("");
    try { await api("/kyc", { method: "POST", body: f }); refresh(); } catch (x) { setErr(x.message); }
  }
  return (
    <>
      <h1>KYC verification</h1>
      {user.kyc_status === "verified"
        ? <div className="panel"><p className="ok">Verified. Aadhaar ending {user.aadhaar_last4}. Your Aadhaar is stored only as a hash.</p></div>
        : <form onSubmit={submit} className="panel">
            <input placeholder="PAN (ABCDE1234F)" value={f.pan} onChange={(e) => setF({ ...f, pan: e.target.value })} required />
            <input placeholder="Aadhaar (12 digits)" value={f.aadhaar} onChange={(e) => setF({ ...f, aadhaar: e.target.value })} required />
            <Err t={err} /><button className="primary">Verify identity</button>
          </form>}
    </>
  );
}

/* ---------------- Fraud watch ---------------- */
export function Fraud() {
  const [d, setD] = useState(null);
  const load = () => api("/fraud/overview").then(setD);
  useEffect(() => { load(); }, []);
  if (!d) return <Loading />;
  return (
    <>
      <h1>Fraud watch</h1>
      <section className="panel"><h2>Organizer trust</h2>
        <table><thead><tr><th>Organizer</th><th>Auctions checked</th><th>Average risk</th><th>Alerts</th></tr></thead>
          <tbody>{d.organizers.map((o) => <tr key={o.name}><td>{o.name}</td><td>{o.auctions}</td><td><Risk v={o.avg_risk} /></td><td>{o.alerts}</td></tr>)}</tbody></table>
      </section>
      <section className="panel"><h2>Risk score per auction</h2>
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={d.series}><XAxis dataKey="label" interval={0} angle={-20} textAnchor="end" height={70} /><YAxis domain={[0, 100]} /><Tooltip />
            <Bar dataKey="risk">{d.series.map((x, i) => <Cell key={i} fill={x.risk >= 60 ? "#b42318" : x.risk >= 35 ? "#a87b1e" : "#0e5e4c"} />)}</Bar>
          </BarChart>
        </ResponsiveContainer>
      </section>
      <section className="panel"><h2>Alerts</h2>
        {d.alerts.length === 0 ? <p className="muted">No alerts. All auctions look normal.</p> :
          <table><thead><tr><th>Group</th><th>Type</th><th>Risk</th><th>Why it was flagged</th><th /></tr></thead>
            <tbody>{d.alerts.map((a) => (
              <tr key={a.id}><td>{a.group}</td><td>{a.kind}</td><td><Risk v={a.risk} /></td><td>{a.details}</td>
                <td>{a.status === "open" ? <button onClick={() => api(`/fraud/alerts/${a.id}/resolve`, { method: "POST" }).then(load)}>Mark resolved</button> : "Resolved"}</td></tr>))}
            </tbody></table>}
      </section>
    </>
  );
}

/* ---------------- Ledger ---------------- */
export function Ledger() {
  const [rows, setRows] = useState(null);
  const [v, setV] = useState(null);
  useEffect(() => { api("/ledger").then(setRows); }, []);
  if (!rows) return <Loading />;
  return (
    <>
      <h1>Audit ledger</h1>
      <p className="muted">Each entry contains the hash of the one before it. Editing any record breaks the chain.</p>
      <button className="primary" onClick={() => api("/ledger/verify").then(setV)}>Verify ledger integrity</button>
      {v && <p className={v.valid ? "ok" : "err"}>{v.valid ? `Ledger intact: ${v.entries} entries verified.` : `Tampering detected at entry #${v.broken_at}.`}</p>}
      <section className="panel"><table><thead><tr><th>#</th><th>Event</th><th>Details</th><th>Hash</th></tr></thead>
        <tbody>{rows.map((e) => <tr key={e.id}><td>{e.id}</td><td>{e.event}</td><td className="small">{e.payload}</td><td className="small">{e.hash.slice(0, 14)}…</td></tr>)}</tbody></table></section>
    </>
  );
}