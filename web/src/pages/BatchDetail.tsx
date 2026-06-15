import { useParams } from "react-router-dom";
import { useState } from "react";
import useSWR from "swr";
import { fetcher } from "../api";
import { STATUS_BADGE, fmtDuration } from "./Batches";

export default function BatchDetail() {
  const { batchId } = useParams<{ batchId: string }>();
  const { data: b } = useSWR(`/admin/batches/${batchId}`, fetcher, { refreshInterval: 5000 });
  const [showRaw, setShowRaw] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);

  if (!b) return <p style={{ color: "var(--text-dim)" }}>Loading…</p>;

  const pct = b.total ? Math.round(((b.completed + b.failed) / b.total) * 100) : 0;
  const outByCid: Record<string, any> = {};
  for (const o of b.output_lines || []) outByCid[o.custom_id] = o;

  return (
    <>
      <h1 className="page-title">
        Batch <span className="mono" style={{ fontSize: 13, color: "var(--text-dim)" }}>{b.id}</span>
        <span className={`badge ${STATUS_BADGE[b.status] ?? "blue"}`}>{b.status}</span>
      </h1>
      <p className="page-sub">
        {b.endpoint} · created {new Date(b.created_at).toLocaleString()}
        {b.completed_at && <> · finished {new Date(b.completed_at).toLocaleString()}</>}
      </p>

      <div className="cards">
        <div className="card">
          <div className="label">Progress</div>
          <div className="value">{pct}%</div>
          <div className="progress" style={{ marginTop: 8 }}>
            <div className={`progress-fill ${b.failed ? "warn" : ""}`} style={{ width: `${pct}%` }} />
          </div>
        </div>
        <div className="card accent-green">
          <div className="label">Completed</div>
          <div className="value">{b.completed}<span style={{ fontSize: 14, color: "var(--text-faint)" }}> / {b.total}</span></div>
        </div>
        <div className={`card ${b.failed ? "accent-red" : ""}`}>
          <div className="label">Failed</div>
          <div className="value" style={{ color: b.failed ? "var(--red)" : undefined }}>{b.failed}</div>
        </div>
        <div className="card">
          <div className="label">Duration</div>
          <div className="value" style={{ fontSize: 20 }}>{fmtDuration(b.duration_ms)}</div>
        </div>
        <div className="card">
          <div className="label">Tokens</div>
          <div className="value" style={{ fontSize: 20 }}>
            {(b.items || []).reduce((s: number, i: any) => s + (i.total_tokens ?? 0), 0).toLocaleString()}
          </div>
          <div className="sub">across all items</div>
        </div>
        <div className="card">
          <div className="label">API key</div>
          <div className="value" style={{ fontSize: 16 }}>{b.api_key_name ?? "—"}</div>
        </div>
      </div>

      {b.metadata && (
        <div className="panel">
          <h2>Metadata</h2>
          <div className="perm-grid">
            {Object.entries(b.metadata).map(([k, v]) => (
              <span key={k} className="perm-pill readonly">{k} = {String(v)}</span>
            ))}
          </div>
        </div>
      )}

      {b.error && (
        <div className="panel" style={{ borderColor: "rgba(251,113,133,0.4)" }}>
          <h2 style={{ color: "var(--red)" }}>Batch error</h2>
          <pre className="code">{b.error}</pre>
        </div>
      )}

      <div className="panel">
        <h2>Items ({(b.items || []).length})</h2>
        <table>
          <thead>
            <tr>
              <th></th><th>Custom ID</th><th>Model</th><th>Status</th>
              <th>Tokens</th><th>Result preview</th>
            </tr>
          </thead>
          <tbody>
            {(b.items || []).map((it: any) => (
              <>
                <tr key={it.custom_id} onClick={() => setExpanded(expanded === it.custom_id ? null : it.custom_id)}>
                  <td style={{ width: 24, color: "var(--text-faint)" }}>{expanded === it.custom_id ? "▾" : "▸"}</td>
                  <td className="mono">{it.custom_id}</td>
                  <td style={{ color: "var(--text-dim)" }}>{it.model ?? "—"}</td>
                  <td>
                    {it.status_code == null ? (
                      <span className="badge amber">pending</span>
                    ) : it.status_code < 400 ? (
                      <span className="badge green">{it.status_code}</span>
                    ) : (
                      <span className="badge red">{it.status_code}</span>
                    )}
                  </td>
                  <td>
                    {it.total_tokens != null ? (
                      <span title={`${it.prompt_tokens} prompt · ${it.completion_tokens ?? 0} completion`}>
                        {it.total_tokens}
                      </span>
                    ) : "—"}
                  </td>
                  <td style={{ color: "var(--text-dim)", maxWidth: 420, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {it.error ? <span style={{ color: "var(--red)" }}>{String(it.error).slice(0, 120)}</span> : it.preview ?? "—"}
                  </td>
                </tr>
                {expanded === it.custom_id && (
                  <tr key={`${it.custom_id}-detail`} style={{ cursor: "default" }}>
                    <td colSpan={6} style={{ background: "rgba(0,0,0,0.25)" }}>
                      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14, padding: "8px 4px" }}>
                        <div>
                          <div style={{ fontSize: 11, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 6 }}>Request</div>
                          <pre className="code" style={{ maxHeight: 260 }}>
                            {JSON.stringify((b.input_lines || []).find((l: any) => l.custom_id === it.custom_id)?.body, null, 2)}
                          </pre>
                        </div>
                        <div>
                          <div style={{ fontSize: 11, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.1em", marginBottom: 6 }}>Response</div>
                          <pre className="code" style={{ maxHeight: 260 }}>
                            {JSON.stringify(outByCid[it.custom_id]?.response?.body ?? outByCid[it.custom_id]?.error ?? null, null, 2)}
                          </pre>
                        </div>
                      </div>
                    </td>
                  </tr>
                )}
              </>
            ))}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <h2 style={{ cursor: "pointer" }} onClick={() => setShowRaw(!showRaw)}>
          Raw payloads {showRaw ? "▾" : "▸"}
        </h2>
        {showRaw && (
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
            <div>
              <div style={{ fontSize: 11, color: "var(--text-faint)", marginBottom: 6 }}>INPUT LINES</div>
              <pre className="code">{JSON.stringify(b.input_lines, null, 2)}</pre>
            </div>
            <div>
              <div style={{ fontSize: 11, color: "var(--text-faint)", marginBottom: 6 }}>OUTPUT LINES</div>
              <pre className="code">{JSON.stringify(b.output_lines, null, 2)}</pre>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
