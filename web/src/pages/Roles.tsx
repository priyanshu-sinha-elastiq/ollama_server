import useSWR from "swr";
import { useState } from "react";
import { api, fetcher, hasPerm } from "../api";

export default function Roles() {
  const { data: roles, mutate } = useSWR("/admin/roles", fetcher);
  const { data: vocab } = useSWR("/admin/permissions", fetcher);
  const [showCreate, setShowCreate] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canWrite = hasPerm("roles:write");
  const allPerms: string[] = vocab?.permissions ?? [];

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
      <h1 className="page-title">Roles</h1>
      <p className="page-sub">
        Permission sets assigned to users. Built-in roles (admin, operator, viewer) are immutable.
      </p>

      {error && (
        <div className="panel" style={{ borderColor: "rgba(251,113,133,0.4)" }}>
          <span style={{ color: "var(--red)", fontSize: 13 }}>{error}</span>
        </div>
      )}

      {canWrite && (
        <div style={{ marginBottom: 18 }}>
          <button className="btn" onClick={() => setShowCreate(!showCreate)}>
            {showCreate ? "Cancel" : "+ New role"}
          </button>
        </div>
      )}

      {showCreate && (
        <RoleEditor
          allPerms={allPerms}
          onSubmit={(p) =>
            run(() => api("/admin/roles", { method: "POST", body: JSON.stringify(p) })).then(() =>
              setShowCreate(false)
            )
          }
        />
      )}

      {(roles || []).map((r: any) => (
        <div className="panel" key={r.id}>
          <h2>
            {r.name}
            <span className="mono" style={{ color: "var(--text-faint)", fontWeight: 400 }}>({r.id})</span>
            {r.built_in && <span className="badge violet">built-in</span>}
            {canWrite && !r.built_in && (
              <button
                className="btn danger"
                style={{ marginLeft: "auto" }}
                onClick={() => {
                  if (confirm(`Delete role "${r.id}"?`)) run(() => api(`/admin/roles/${r.id}`, { method: "DELETE" }));
                }}
              >
                Delete
              </button>
            )}
          </h2>
          {r.description && <p style={{ color: "var(--text-dim)", fontSize: 12.5, marginTop: -8 }}>{r.description}</p>}
          <div className="perm-grid">
            {r.permissions.includes("*") ? (
              <span className="perm-pill on readonly">* — all permissions</span>
            ) : r.built_in ? (
              r.permissions.map((p: string) => (
                <span key={p} className="perm-pill on readonly">{p}</span>
              ))
            ) : (
              allPerms.map((p) => {
                const on = r.permissions.includes(p);
                return (
                  <span
                    key={p}
                    className={`perm-pill ${on ? "on" : ""} ${canWrite ? "" : "readonly"}`}
                    onClick={() => {
                      if (!canWrite) return;
                      const next = on ? r.permissions.filter((x: string) => x !== p) : [...r.permissions, p];
                      run(() =>
                        api(`/admin/roles/${r.id}`, { method: "PATCH", body: JSON.stringify({ permissions: next }) })
                      );
                    }}
                  >
                    {p}
                  </span>
                );
              })
            )}
          </div>
        </div>
      ))}
    </>
  );
}

function RoleEditor({ allPerms, onSubmit }: { allPerms: string[]; onSubmit: (p: any) => void }) {
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [perms, setPerms] = useState<string[]>([]);

  return (
    <div className="panel">
      <h2>New role</h2>
      <div className="row">
        <input
          className="input"
          placeholder="Slug (e.g. key-manager)"
          value={id}
          onChange={(e) => setId(e.target.value.toLowerCase())}
        />
        <input className="input" placeholder="Display name" value={name} onChange={(e) => setName(e.target.value)} />
        <input
          className="input"
          placeholder="Description (optional)"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </div>
      <div className="perm-grid" style={{ marginBottom: 16 }}>
        {allPerms.map((p) => (
          <span
            key={p}
            className={`perm-pill ${perms.includes(p) ? "on" : ""}`}
            onClick={() => setPerms(perms.includes(p) ? perms.filter((x) => x !== p) : [...perms, p])}
          >
            {p}
          </span>
        ))}
      </div>
      <button
        className="btn"
        disabled={!id || !name || perms.length === 0}
        onClick={() => onSubmit({ id, name, description: description || null, permissions: perms })}
      >
        Create role
      </button>
    </div>
  );
}
