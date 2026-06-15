import useSWR from "swr";
import { useState } from "react";
import { api, fetcher, getUser, hasPerm } from "../api";

const ROLE_BADGE: Record<string, string> = { admin: "violet", operator: "cyan", viewer: "gray" };

export default function Users() {
  const { data: users, mutate } = useSWR("/admin/users", fetcher);
  const { data: roles } = useSWR("/admin/roles", fetcher);
  const [showCreate, setShowCreate] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canWrite = hasPerm("users:write");
  const me = getUser();

  async function run(fn: () => Promise<any>) {
    setError(null);
    try {
      await fn();
      await mutate();
    } catch (e: any) {
      try {
        setError(JSON.parse(e.message)?.detail?.error?.message ?? e.message);
      } catch {
        setError(e.message);
      }
    }
  }

  return (
    <>
      <h1 className="page-title">Users</h1>
      <p className="page-sub">Dashboard accounts. Each user has one role; roles define permissions.</p>

      {error && (
        <div className="panel" style={{ borderColor: "rgba(251,113,133,0.4)" }}>
          <span style={{ color: "var(--red)", fontSize: 13 }}>{error}</span>
        </div>
      )}

      {canWrite && (
        <div style={{ marginBottom: 18 }}>
          <button className="btn" onClick={() => setShowCreate(!showCreate)}>
            {showCreate ? "Cancel" : "+ New user"}
          </button>
        </div>
      )}

      {showCreate && (
        <CreateUser
          roles={roles || []}
          onSubmit={(p) =>
            run(() => api("/admin/users", { method: "POST", body: JSON.stringify(p) })).then(() =>
              setShowCreate(false)
            )
          }
        />
      )}

      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>User</th>
              <th>Role</th>
              <th>Status</th>
              <th>Created</th>
              <th>Last login</th>
              {canWrite && <th></th>}
            </tr>
          </thead>
          <tbody>
            {(users || []).map((u: any) => (
              <tr key={u.id} style={{ cursor: "default" }}>
                <td>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <div className="user-avatar" style={{ width: 26, height: 26, fontSize: 10 }}>
                      {u.username.slice(0, 2).toUpperCase()}
                    </div>
                    <span style={{ fontWeight: 600 }}>{u.username}</span>
                    {me?.id === u.id && <span className="badge cyan">you</span>}
                  </div>
                </td>
                <td>
                  {canWrite ? (
                    <select
                      className="select"
                      style={{ width: 140 }}
                      value={u.role}
                      onChange={(e) =>
                        run(() =>
                          api(`/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ role: e.target.value }) })
                        )
                      }
                    >
                      {(roles || []).map((r: any) => (
                        <option key={r.id} value={r.id}>{r.id}</option>
                      ))}
                    </select>
                  ) : (
                    <span className={`badge ${ROLE_BADGE[u.role] ?? "violet"}`}>{u.role}</span>
                  )}
                </td>
                <td>
                  <span className={`badge ${u.active ? "green" : "gray"}`}>{u.active ? "active" : "disabled"}</span>
                </td>
                <td style={{ color: "var(--text-dim)" }}>{u.created_at ? new Date(u.created_at).toLocaleDateString() : "—"}</td>
                <td style={{ color: "var(--text-dim)" }}>{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "never"}</td>
                {canWrite && (
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    <button
                      className="btn secondary"
                      onClick={() =>
                        run(() =>
                          api(`/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ active: !u.active }) })
                        )
                      }
                    >
                      {u.active ? "Disable" : "Enable"}
                    </button>{" "}
                    <button
                      className="btn danger"
                      disabled={me?.id === u.id}
                      onClick={() => {
                        if (confirm(`Delete user "${u.username}"?`))
                          run(() => api(`/admin/users/${u.id}`, { method: "DELETE" }));
                      }}
                    >
                      Delete
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function CreateUser({ roles, onSubmit }: { roles: any[]; onSubmit: (p: any) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("viewer");

  return (
    <div className="panel">
      <h2>New user</h2>
      <div className="row">
        <input className="input" placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} />
        <input
          className="input"
          type="password"
          placeholder="Password (min 8 chars)"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <select className="select" value={role} onChange={(e) => setRole(e.target.value)}>
          {roles.map((r: any) => (
            <option key={r.id} value={r.id}>{r.id} — {r.name}</option>
          ))}
        </select>
      </div>
      <button className="btn" disabled={!username || password.length < 8} onClick={() => onSubmit({ username, password, role })}>
        Create user
      </button>
    </div>
  );
}
