import useSWR from "swr";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, fetcher, hasPerm } from "../api";

const ALL_SCOPES = ["chat", "embeddings", "models", "batches"];

export default function ApiKeys() {
  const { data, mutate } = useSWR("/admin/keys", fetcher);
  const [showCreate, setShowCreate] = useState(false);
  const [newKey, setNewKey] = useState<string | null>(null);
  const canWrite = hasPerm("keys:write");

  async function create(payload: any) {
    const created = await api<any>("/admin/keys", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setNewKey(created.key);
    setShowCreate(false);
    await mutate();
  }

  async function toggle(id: string, active: boolean) {
    await api(`/admin/keys/${id}`, { method: "PATCH", body: JSON.stringify({ active }) });
    await mutate();
  }

  async function remove(id: string) {
    if (!confirm("Delete this key? Existing analytics will be preserved.")) return;
    await api(`/admin/keys/${id}`, { method: "DELETE" });
    await mutate();
  }

  return (
    <>
      <h1 className="page-title">API Keys</h1>
      <p className="page-sub">Data-plane credentials for /v1 endpoints, with scopes, quotas and model allowlists.</p>

      {newKey && (
        <div className="panel" style={{ borderColor: "rgba(52,211,153,0.45)", boxShadow: "0 0 28px rgba(52,211,153,0.12)" }}>
          <h2 style={{ color: "var(--green)" }}>Key created — copy it now, it won't be shown again</h2>
          <pre className="code">{newKey}</pre>
          <button className="btn secondary" onClick={() => setNewKey(null)}>Dismiss</button>
        </div>
      )}

      {canWrite && (
        <div style={{ marginBottom: 18 }}>
          <button className="btn" onClick={() => setShowCreate(!showCreate)}>
            {showCreate ? "Cancel" : "+ Create key"}
          </button>
        </div>
      )}

      {showCreate && <CreateForm onSubmit={create} onCancel={() => setShowCreate(false)} />}

      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Prefix</th>
              <th>Status</th>
              <th>Scopes</th>
              <th>RPM</th>
              <th>Monthly tokens</th>
              <th>Created</th>
              {canWrite && <th></th>}
            </tr>
          </thead>
          <tbody>
            {(data || []).map((k: any) => (
              <tr key={k.id}>
                <td><Link to={`/keys/${k.id}`} style={{ fontWeight: 600 }}>{k.name}</Link></td>
                <td className="mono">{k.key_prefix}…</td>
                <td>
                  <span className={`badge ${k.active ? "green" : "gray"}`}>
                    {k.active ? "active" : "disabled"}
                  </span>
                </td>
                <td>
                  {k.scopes?.length ? (
                    <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap" }}>
                      {k.scopes.map((s: string) => <span key={s} className="badge cyan">{s}</span>)}
                    </span>
                  ) : (
                    <span className="badge violet">all</span>
                  )}
                </td>
                <td>{k.rpm_limit ?? "—"}</td>
                <td>{k.monthly_token_limit?.toLocaleString() ?? "—"}</td>
                <td style={{ color: "var(--text-dim)" }}>{new Date(k.created_at).toLocaleDateString()}</td>
                {canWrite && (
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    <button className="btn secondary" onClick={() => toggle(k.id, !k.active)}>
                      {k.active ? "Disable" : "Enable"}
                    </button>{" "}
                    <button className="btn danger" onClick={() => remove(k.id)}>Delete</button>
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

function CreateForm({ onSubmit, onCancel }: { onSubmit: (p: any) => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [rpm, setRpm] = useState("");
  const [monthly, setMonthly] = useState("");
  const [models, setModels] = useState("");
  const [cache, setCache] = useState(true);
  const [keepAlive, setKeepAlive] = useState("");
  const [scopes, setScopes] = useState<string[]>([]);

  return (
    <div className="panel">
      <h2>Create new key</h2>
      <div className="row">
        <input className="input" placeholder="Name (e.g. discover-prod)" value={name} onChange={(e) => setName(e.target.value)} />
        <input className="input" placeholder="Rate limit (req/min)" value={rpm} onChange={(e) => setRpm(e.target.value)} />
        <input className="input" placeholder="Monthly token limit" value={monthly} onChange={(e) => setMonthly(e.target.value)} />
      </div>
      <div className="row">
        <input
          className="input"
          placeholder="Allowed models (comma-separated, blank = all)"
          value={models}
          onChange={(e) => setModels(e.target.value)}
        />
        <input
          className="input"
          placeholder="KV keep_alive (e.g. 10m, 1h, -1)"
          value={keepAlive}
          onChange={(e) => setKeepAlive(e.target.value)}
        />
        <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <input type="checkbox" checked={cache} onChange={(e) => setCache(e.target.checked)} />
          Cache enabled
        </label>
      </div>
      <div style={{ marginBottom: 16 }}>
        <div style={{ fontSize: 11, color: "var(--text-dim)", textTransform: "uppercase", letterSpacing: "0.12em", marginBottom: 8 }}>
          Scopes (none selected = all)
        </div>
        <div className="perm-grid">
          {ALL_SCOPES.map((s) => (
            <span
              key={s}
              className={`perm-pill ${scopes.includes(s) ? "on" : ""}`}
              onClick={() => setScopes(scopes.includes(s) ? scopes.filter((x) => x !== s) : [...scopes, s])}
            >
              {s}
            </span>
          ))}
        </div>
      </div>
      <button
        className="btn"
        disabled={!name}
        onClick={() =>
          onSubmit({
            name,
            rpm_limit: rpm ? parseInt(rpm) : null,
            monthly_token_limit: monthly ? parseInt(monthly) : null,
            allowed_models: models ? models.split(",").map((s) => s.trim()).filter(Boolean) : null,
            scopes: scopes.length ? scopes : null,
            cache_enabled: cache,
            keep_alive_default: keepAlive || null,
          })
        }
      >
        Create
      </button>{" "}
      <button className="btn secondary" onClick={onCancel}>Cancel</button>
    </div>
  );
}
