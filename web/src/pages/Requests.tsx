import useSWR from "swr";
import { useState } from "react";
import { Link } from "react-router-dom";
import { fetcher } from "../api";

export default function Requests() {
  const [offset, setOffset] = useState(0);
  const [onlyErrors, setOnlyErrors] = useState(false);
  const limit = 50;

  const q = `/admin/requests?limit=${limit}&offset=${offset}${onlyErrors ? "&only_errors=true" : ""}`;
  const { data } = useSWR(q, fetcher);

  return (
    <>
      <h1 className="page-title">Requests</h1>
      <div className="row" style={{ marginBottom: 16 }}>
        <label style={{ display: "flex", alignItems: "center", gap: 6, flex: 0 }}>
          <input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)} />
          Only errors
        </label>
      </div>
      <div className="panel">
        <table>
          <thead>
            <tr>
              <th>Time</th><th>Endpoint</th><th>Model</th>
              <th>Tokens</th><th>Latency</th><th>TTFT</th>
              <th>Cache</th><th>KV</th><th>Stream</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            {(data || []).map((r: any) => (
              <tr key={r.id} onClick={() => (window.location.href = `/requests/${r.id}`)}>
                <td>{new Date(r.created_at).toLocaleString()}</td>
                <td>{r.endpoint}</td>
                <td>{r.model}</td>
                <td>{r.total_tokens}</td>
                <td>{r.latency_ms.toFixed(0)} ms</td>
                <td>{r.ttft_ms != null ? `${r.ttft_ms.toFixed(0)} ms` : "—"}</td>
                <td>{r.cache_hit ? <span className="badge green">HIT</span> : <span className="badge gray">MISS</span>}</td>
                <td>{r.kv_warm ? <span className="badge green">warm</span> : <span className="badge gray">cold</span>}</td>
                <td>{r.streamed ? <span className="badge blue">stream</span> : "—"}</td>
                <td>
                  {r.status_code < 400
                    ? <span className="badge green">{r.status_code}</span>
                    : <span className="badge red">{r.status_code}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row">
        <button className="btn secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>
          ← Prev
        </button>
        <button className="btn secondary" onClick={() => setOffset(offset + limit)}>
          Next →
        </button>
      </div>
    </>
  );
}
