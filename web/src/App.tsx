import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { getToken, getUser, hasPerm, setToken, setUser } from "./api";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import ApiKeys from "./pages/ApiKeys";
import Requests from "./pages/Requests";
import RequestDetail from "./pages/RequestDetail";
import KeyDetail from "./pages/KeyDetail";
import Live from "./pages/Live";
import Batches from "./pages/Batches";
import BatchDetail from "./pages/BatchDetail";
import Users from "./pages/Users";
import Roles from "./pages/Roles";

const I = {
  dash: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <rect x="3" y="3" width="7.5" height="7.5" rx="1.6" /><rect x="13.5" y="3" width="7.5" height="7.5" rx="1.6" />
      <rect x="3" y="13.5" width="7.5" height="7.5" rx="1.6" /><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.6" />
    </svg>
  ),
  key: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="8" cy="14" r="4.2" /><path d="M11 11L20 2m-4.5 1.5l3 3M13 9l2.5 2.5" strokeLinecap="round" />
    </svg>
  ),
  req: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path d="M4 17l4-9 4 6 3-4 5 7" /><path d="M3 21h18" />
    </svg>
  ),
  batch: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round">
      <path d="M12 2l9 5-9 5-9-5 9-5z" /><path d="M3 12l9 5 9-5" /><path d="M3 17l9 5 9-5" />
    </svg>
  ),
  live: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path d="M2 12h4l3-8 4 16 3-8h6" />
    </svg>
  ),
  users: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.8-3.5 3.4-5.5 6.5-5.5s5.7 2 6.5 5.5" />
      <circle cx="17.5" cy="9.5" r="2.5" /><path d="M16 14.7c2.5.3 4.6 1.9 5.4 4.8" />
    </svg>
  ),
  shield: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round">
      <path d="M12 2l8 3.5v5.2c0 5-3.4 9.4-8 11.3-4.6-1.9-8-6.3-8-11.3V5.5L12 2z" />
      <path d="M9 12l2 2 4-4.5" strokeLinecap="round" />
    </svg>
  ),
  out: (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" width="15" height="15">
      <path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4" /><path d="M16 17l5-5-5-5M21 12H9" />
    </svg>
  ),
};

function Layout({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate();
  const user = getUser();
  const initials = (user?.username ?? "?").slice(0, 2).toUpperCase();

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">⌬</div>
          <div>
            <div className="brand-name">OLLAMA</div>
            <div className="brand-sub">control deck</div>
          </div>
        </div>

        <nav className="nav">
          <div className="nav-section">Analytics</div>
          <NavLink to="/" end>{I.dash} Dashboard</NavLink>
          <NavLink to="/requests">{I.req} Requests</NavLink>
          <NavLink to="/batches">{I.batch} Batches</NavLink>
          <NavLink to="/live">{I.live} Live Feed</NavLink>

          <div className="nav-section">Access</div>
          {hasPerm("keys:read") && <NavLink to="/keys">{I.key} API Keys</NavLink>}
          {hasPerm("users:read") && <NavLink to="/users">{I.users} Users</NavLink>}
          {hasPerm("roles:read") && <NavLink to="/roles">{I.shield} Roles</NavLink>}
        </nav>

        <div className="user-chip">
          <div className="user-avatar">{initials}</div>
          <div className="user-meta">
            <div className="user-name">{user?.username ?? "unknown"}</div>
            <div className="user-role">{user?.role ?? "—"}</div>
          </div>
          <button
            className="logout-btn"
            title="Log out"
            onClick={() => {
              setToken(null);
              setUser(null);
              navigate("/login");
            }}
          >
            {I.out}
          </button>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}

function Protected({ children }: { children: React.ReactNode }) {
  if (!getToken()) return <Navigate to="/login" replace />;
  return <Layout>{children}</Layout>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/" element={<Protected><Dashboard /></Protected>} />
      <Route path="/keys" element={<Protected><ApiKeys /></Protected>} />
      <Route path="/keys/:keyId" element={<Protected><KeyDetail /></Protected>} />
      <Route path="/requests" element={<Protected><Requests /></Protected>} />
      <Route path="/requests/:reqId" element={<Protected><RequestDetail /></Protected>} />
      <Route path="/batches" element={<Protected><Batches /></Protected>} />
      <Route path="/batches/:batchId" element={<Protected><BatchDetail /></Protected>} />
      <Route path="/live" element={<Protected><Live /></Protected>} />
      <Route path="/users" element={<Protected><Users /></Protected>} />
      <Route path="/roles" element={<Protected><Roles /></Protected>} />
    </Routes>
  );
}
