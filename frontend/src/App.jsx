import { useEffect, useState } from "react";
import { Routes, Route, NavLink, Navigate, useNavigate } from "react-router-dom";
import { api } from "./api";
import { Auth } from "./auth";
import { Login, Dashboard, Groups, GroupDetail, Auction, Payments, Kyc, Fraud, Ledger } from "./pages";

export default function App() {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const nav = useNavigate();
  useEffect(() => {
    if (!localStorage.getItem("token")) return setReady(true);
    api("/me").then(setUser).catch(() => localStorage.removeItem("token")).finally(() => setReady(true));
  }, []);
  const logout = () => { localStorage.removeItem("token"); setUser(null); nav("/"); };
  const refresh = () => api("/me").then(setUser);
  if (!ready) return null;
  if (!user) return <Auth.Provider value={{ setUser }}><Login /></Auth.Provider>;
  const staff = user.role !== "member";
  return (
    <Auth.Provider value={{ user, setUser, logout, refresh }}>
      <div className="shell">
        <aside>
          <h2>ChitTrust</h2>
          <nav>
            <NavLink to="/" end>Dashboard</NavLink>
            <NavLink to="/groups">Chit groups</NavLink>
            {user.role === "member" && <NavLink to="/payments">My payments</NavLink>}
            <NavLink to="/kyc">KYC</NavLink>
            {staff && <NavLink to="/fraud">Fraud watch</NavLink>}
            <NavLink to="/ledger">Audit ledger</NavLink>
          </nav>
          <div className="who">
            <b>{user.name}</b>
            <span>{user.role} · KYC {user.kyc_status}</span>
            <button onClick={logout}>Log out</button>
          </div>
        </aside>
        <main>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/groups" element={<Groups />} />
            <Route path="/groups/:id" element={<GroupDetail />} />
            <Route path="/auction/:id" element={<Auction />} />
            <Route path="/payments" element={<Payments />} />
            <Route path="/kyc" element={<Kyc />} />
            <Route path="/fraud" element={staff ? <Fraud /> : <Navigate to="/" />} />
            <Route path="/ledger" element={<Ledger />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </main>
      </div>
    </Auth.Provider>
  );
}