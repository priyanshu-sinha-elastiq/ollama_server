import { useParams } from "react-router-dom";
import useSWR from "swr";
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetcher } from "../api";

export default function KeyDetail() {
  const { keyId } = useParams<{ keyId: string }>();
  const { data: keys } = useSWR("/admin/keys", fetcher);
  const k = (keys || []).find((x: any) => x.id === keyId);

  const { data: ts } = useSWR(
    `/admin/stats/timeseries?hours=24&bucket=hour&api_key_id=${keyId}`,
    fetcher
  );
  const { data: byModel } = useSWR(
    `/admin/stats/by-model?hours=24&api_key_id=${keyId}`,
    fetcher
  );
  const { data: requests } = useSWR(
    `/admin/requests?api_key_id=${keyId}&limit=20`,
    fetcher
  );

  return (
    <>
      <h1 className="page-title">{k?.name ?? "Key"} <span className="mono" style={{ fontSize: 13, color: "#8f97ad" }}>{k?.key_prefix}…</span></h1>

      <div className="cards">
        <div className="card"><div className="label">Status</div><div className="value"><span className={`badge ${k?.active ? "green" : "gray"}`}>{k?.active ? "active" : "disabled"}</span></div></div>
        <div className="card"><div className="label">RPM limit</div><div className="value">{k?.rpm_limit ?? "—"}</div></div>
        <div className="card"><div className="label">Monthly tokens</div><div className="value">{k?.monthly_token_limit?.toLocaleString() ?? "—"}</div></div>
        <div className="card"><div className="label">Cache</div><div className="value">{k?.cache_enabled ? "on" : "off"}</div></div>
      </div>

      <div className="panel">
        <h2>Last 24h</h2>
        <div style={{ width: "100%", height: 240 }}>
          <ResponsiveContainer>
            <AreaChart data={ts || []}>
              <CartesianGrid stroke="#1c2233" />
              <XAxis dataKey="bucket" stroke="#666" tick={{ fontSize: 11 }} />
              <YAxis stroke="#666" tick={{ fontSize: 11 }} />
              <Tooltip contentStyle={{ background: "#0b0e14", border: "1px solid #1c2233" }} />
              <Legend />
              <Area type="monotone" dataKey="requests" stroke="#6ab7ff" fill="#6ab7ff33" />
              <Area type="monotone" dataKey="total_tokens" stroke="#a78bfa" fill="#a78bfa33" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel">
        <h2>Models used</h2>
        <div style={{ width: "100%", height: 220 }}>
          <ResponsiveContainer>
            <BarChart data={byModel || []}>
              <CartesianGrid stroke="#1c2233" />
              <XAxis dataKey="model" stroke="#666" tick={{ fontSize: 11 }} />
              <YAxis stroke="#666" tick={{ fontSize: 11 }} />
              <Tooltip contentStyle={{ background: "#0b0e14", border: "1px solid #1c2233" }} />
              <Bar dataKey="requests" fill="#a78bfa" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel">
        <h2>Recent requests</h2>
        <table>
          <thead>
            <tr><th>Time</th><th>Endpoint</th><th>Model</th><th>Tokens</th><th>Latency</th><th>Cache</th><th>Status</th></tr>
          </thead>
          <tbody>
            {(requests || []).map((r: any) => (
              <tr key={r.id} onClick={() => (window.location.href = `/requests/${r.id}`)}>
                <td>{new Date(r.created_at).toLocaleTimeString()}</td>
                <td>{r.endpoint}</td>
                <td>{r.model}</td>
                <td>{r.total_tokens}</td>
                <td>{r.latency_ms.toFixed(0)} ms</td>
                <td>{r.cache_hit ? <span className="badge green">HIT</span> : <span className="badge gray">MISS</span>}</td>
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
    </>
  );
}
