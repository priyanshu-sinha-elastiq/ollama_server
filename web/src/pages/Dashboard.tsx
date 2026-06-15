import useSWR from "swr";
import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetcher } from "../api";

const WINDOWS = [
  { label: "1h", h: 1, bucket: "minute" },
  { label: "24h", h: 24, bucket: "hour" },
  { label: "7d", h: 24 * 7, bucket: "hour" },
  { label: "30d", h: 24 * 30, bucket: "day" },
];

const TOOLTIP_STYLE = {
  background: "rgba(8, 10, 22, 0.95)",
  border: "1px solid rgba(139, 92, 246, 0.35)",
  borderRadius: 10,
  fontSize: 12,
  backdropFilter: "blur(8px)",
};

const BAR_COLORS = ["#22d3ee", "#8b5cf6", "#f472b6", "#34d399", "#fbbf24", "#60a5fa"];

function fmtBucket(v: string) {
  const d = new Date(v);
  return isNaN(d.getTime()) ? v : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function ChartDefs() {
  return (
    <defs>
      {[
        ["gCyan", "#22d3ee"],
        ["gViolet", "#8b5cf6"],
        ["gGreen", "#34d399"],
        ["gAmber", "#fbbf24"],
        ["gRed", "#fb7185"],
      ].map(([id, color]) => (
        <linearGradient key={id} id={id} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity={0.45} />
          <stop offset="100%" stopColor={color} stopOpacity={0.02} />
        </linearGradient>
      ))}
    </defs>
  );
}

export default function Dashboard() {
  const [w, setW] = useState(WINDOWS[1]);

  const { data: overview } = useSWR(`/admin/stats/overview?hours=${w.h}`, fetcher);
  const { data: ts } = useSWR(`/admin/stats/timeseries?hours=${w.h}&bucket=${w.bucket}`, fetcher);
  const { data: byModel } = useSWR(`/admin/stats/by-model?hours=${w.h}`, fetcher);
  const { data: byKey } = useSWR(`/admin/stats/by-key?hours=${w.h}`, fetcher);

  return (
    <>
      <h1 className="page-title">Dashboard</h1>
      <p className="page-sub">Inference traffic, caching efficiency, and latency across your fleet.</p>

      <div className="segments">
        {WINDOWS.map((opt) => (
          <button key={opt.label} className={w.label === opt.label ? "active" : ""} onClick={() => setW(opt)}>
            {opt.label}
          </button>
        ))}
      </div>

      <div className="cards">
        <div className="card">
          <div className="label">Requests</div>
          <div className="value">{overview?.total_requests?.toLocaleString() ?? "—"}</div>
          <div className="sub">last {w.label}</div>
        </div>
        <div className="card">
          <div className="label">Tokens</div>
          <div className="value">{overview?.total_tokens?.toLocaleString() ?? "—"}</div>
          <div className="sub">prompt + completion</div>
        </div>
        <div className="card accent-green">
          <div className="label">Response cache</div>
          <div className="value">{overview ? `${(overview.cache_hit_rate * 100).toFixed(1)}%` : "—"}</div>
          <div className="sub">{overview?.cache_hits ?? 0} hits</div>
        </div>
        <div className="card accent-amber">
          <div className="label">KV warm</div>
          <div className="value">{overview ? `${(overview.kv_warm_rate * 100).toFixed(1)}%` : "—"}</div>
          <div className="sub">{overview?.kv_warm_hits ?? 0} warm requests</div>
        </div>
        <div className="card">
          <div className="label">Avg latency</div>
          <div className="value">{overview ? `${overview.avg_latency_ms.toFixed(0)}ms` : "—"}</div>
          <div className="sub">end-to-end</div>
        </div>
        <div className={`card ${overview?.errors ? "accent-red" : ""}`}>
          <div className="label">Errors</div>
          <div className="value" style={{ color: overview?.errors ? "var(--red)" : undefined }}>
            {overview?.errors ?? 0}
          </div>
          <div className="sub">status ≥ 400</div>
        </div>
      </div>

      <div className="panel">
        <h2>Traffic</h2>
        <div style={{ width: "100%", height: 300 }}>
          <ResponsiveContainer>
            <AreaChart data={ts || []}>
              <ChartDefs />
              <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
              <XAxis dataKey="bucket" stroke="#5b6275" tick={{ fontSize: 11 }} tickFormatter={fmtBucket} />
              <YAxis stroke="#5b6275" tick={{ fontSize: 11 }} />
              <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={fmtBucket} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area type="monotone" dataKey="requests" stroke="#22d3ee" strokeWidth={2} fill="url(#gCyan)" />
              <Area type="monotone" dataKey="cache_hits" stroke="#34d399" strokeWidth={2} fill="url(#gGreen)" />
              <Area type="monotone" dataKey="kv_warm_hits" stroke="#fbbf24" strokeWidth={1.5} fill="url(#gAmber)" />
              <Area type="monotone" dataKey="errors" stroke="#fb7185" strokeWidth={1.5} fill="url(#gRed)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
        <div className="panel">
          <h2>Tokens</h2>
          <div style={{ width: "100%", height: 230 }}>
            <ResponsiveContainer>
              <AreaChart data={ts || []}>
                <ChartDefs />
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="bucket" stroke="#5b6275" tick={{ fontSize: 11 }} tickFormatter={fmtBucket} />
                <YAxis stroke="#5b6275" tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={fmtBucket} />
                <Area type="monotone" dataKey="total_tokens" stroke="#8b5cf6" strokeWidth={2} fill="url(#gViolet)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="panel">
          <h2>Latency</h2>
          <div style={{ width: "100%", height: 230 }}>
            <ResponsiveContainer>
              <AreaChart data={ts || []}>
                <ChartDefs />
                <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                <XAxis dataKey="bucket" stroke="#5b6275" tick={{ fontSize: 11 }} tickFormatter={fmtBucket} />
                <YAxis stroke="#5b6275" tick={{ fontSize: 11 }} unit="ms" />
                <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={fmtBucket} />
                <Area type="monotone" dataKey="avg_latency_ms" stroke="#34d399" strokeWidth={2} fill="url(#gGreen)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="panel">
        <h2>Requests by model</h2>
        <div style={{ width: "100%", height: 240 }}>
          <ResponsiveContainer>
            <BarChart data={byModel || []}>
              <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
              <XAxis dataKey="model" stroke="#5b6275" tick={{ fontSize: 11 }} />
              <YAxis stroke="#5b6275" tick={{ fontSize: 11 }} />
              <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "rgba(139,92,246,0.06)" }} />
              <Bar dataKey="requests" radius={[6, 6, 0, 0]}>
                {(byModel || []).map((_: any, i: number) => (
                  <Cell key={i} fill={BAR_COLORS[i % BAR_COLORS.length]} fillOpacity={0.85} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel">
        <h2>By API key</h2>
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Requests</th>
              <th>Tokens</th>
              <th>Avg latency</th>
              <th>Errors</th>
            </tr>
          </thead>
          <tbody>
            {(byKey || []).map((row: any) => (
              <tr
                key={row.api_key_id ?? "anon"}
                onClick={() => row.api_key_id && (window.location.href = `/keys/${row.api_key_id}`)}
              >
                <td style={{ fontWeight: 600 }}>{row.name}</td>
                <td>{row.requests}</td>
                <td>{row.tokens.toLocaleString()}</td>
                <td>{row.avg_latency_ms.toFixed(0)} ms</td>
                <td>{row.errors ? <span className="badge red">{row.errors}</span> : <span style={{ color: "var(--text-faint)" }}>0</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
