import useSWR from "swr";
import { useNavigate } from "react-router-dom";
import { fetcher } from "../api";

export const STATUS_BADGE: Record<string, string> = {
  completed: "green",
  failed: "red",
  cancelled: "gray",
  in_progress: "cyan",
  validating: "amber",
};

export function fmtDuration(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms.toFixed(0)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.floor(ms / 60_000)}m ${Math.round((ms % 60_000) / 1000)}s`;
}

export default function Batches() {
  const { data } = useSWR("/admin/batches", fetcher, { refreshInterval: 5000 });
  const navigate = useNavigate();

  return (
    <>
      <h1 className="page-title">Batch jobs</h1>
      <p className="page-sub">Asynchronous bulk chat & embedding jobs. Click a row for per-item results.</p>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>ID</th><th>Endpoint</th><th>Status</th><th>Progress</th>
              <th>Key</th><th>Duration</th><th>Metadata</th><th>Created</th>
            </tr>
          </thead>
          <tbody>
            {(data || []).map((j: any) => {
              const pct = j.total ? Math.round(((j.completed + j.failed) / j.total) * 100) : 0;
              return (
                <tr key={j.id} onClick={() => navigate(`/batches/${j.id}`)}>
                  <td className="mono">{j.id.slice(0, 14)}…</td>
                  <td style={{ color: "var(--text-dim)" }}>{j.endpoint}</td>
                  <td>
                    <span className={`badge ${STATUS_BADGE[j.status] ?? "blue"}`}>{j.status}</span>
                  </td>
                  <td style={{ minWidth: 140 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <div className="progress">
                        <div
                          className={`progress-fill ${j.failed ? "warn" : ""}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span style={{ fontSize: 11, color: "var(--text-dim)", whiteSpace: "nowrap" }}>
                        {j.completed}/{j.total}{j.failed ? ` · ${j.failed}✕` : ""}
                      </span>
                    </div>
                  </td>
                  <td style={{ color: "var(--text-dim)" }}>{j.api_key_name ?? "—"}</td>
                  <td style={{ color: "var(--text-dim)" }}>{fmtDuration(j.duration_ms)}</td>
                  <td>
                    {j.metadata ? (
                      <span style={{ display: "inline-flex", gap: 4, flexWrap: "wrap" }}>
                        {Object.entries(j.metadata).slice(0, 2).map(([k, v]) => (
                          <span key={k} className="badge violet">{k}: {String(v).slice(0, 18)}</span>
                        ))}
                      </span>
                    ) : (
                      <span style={{ color: "var(--text-faint)" }}>—</span>
                    )}
                  </td>
                  <td style={{ color: "var(--text-dim)" }}>{new Date(j.created_at).toLocaleString()}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
