import { useParams } from "react-router-dom";
import useSWR from "swr";
import { fetcher } from "../api";

export default function RequestDetail() {
  const { reqId } = useParams<{ reqId: string }>();
  const { data: r } = useSWR(`/admin/requests/${reqId}`, fetcher);

  if (!r) return <p>Loading…</p>;

  return (
    <>
      <h1 className="page-title">Request <span className="mono" style={{ fontSize: 13 }}>{r.id}</span></h1>

      <div className="cards">
        <div className="card"><div className="label">Endpoint</div><div className="value" style={{ fontSize: 16 }}>{r.endpoint}</div></div>
        <div className="card"><div className="label">Model</div><div className="value" style={{ fontSize: 16 }}>{r.model}</div></div>
        <div className="card"><div className="label">Status</div><div className="value" style={{ fontSize: 16 }}>{r.status_code}</div></div>
        <div className="card"><div className="label">Cache</div><div className="value" style={{ fontSize: 16 }}>{r.cache_hit ? "HIT" : "MISS"}</div></div>
        <div className="card">
          <div className="label">KV cache</div>
          <div className="value" style={{ fontSize: 16 }}>{r.kv_warm ? "warm" : "cold"}</div>
          {r.keep_alive && <div className="sub">keep_alive={r.keep_alive}</div>}
        </div>
        {r.session_id && (
          <div className="card"><div className="label">Session</div><div className="value mono" style={{ fontSize: 12 }}>{r.session_id}</div></div>
        )}
        <div className="card"><div className="label">Tokens</div><div className="value">{r.total_tokens}</div><div className="sub">{r.prompt_tokens} prompt · {r.completion_tokens} completion</div></div>
        <div className="card"><div className="label">Latency</div><div className="value">{r.latency_ms.toFixed(0)} ms</div>{r.ttft_ms && <div className="sub">{r.ttft_ms.toFixed(0)} ms ttft</div>}</div>
      </div>

      {r.error && (
        <div className="panel" style={{ borderColor: "#f87171" }}>
          <h2 style={{ color: "#f87171" }}>Error</h2>
          <pre className="code">{r.error}</pre>
        </div>
      )}

      <div className="panel">
        <h2>Request body</h2>
        <pre className="code">{JSON.stringify(r.request_body, null, 2)}</pre>
      </div>
      <div className="panel">
        <h2>Response body</h2>
        <pre className="code">{JSON.stringify(r.response_body, null, 2)}</pre>
      </div>
    </>
  );
}
