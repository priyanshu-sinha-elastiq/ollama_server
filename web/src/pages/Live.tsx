import { useEffect, useRef, useState } from "react";
import { getToken } from "../api";

interface LiveEvent {
  id: string;
  endpoint: string;
  model: string;
  status_code: number;
  cache_hit: boolean;
  streamed: boolean;
  kv_warm: boolean;
  session_id?: string | null;
  total_tokens: number;
  latency_ms: number;
  created_at: string;
}

export default function Live() {
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${window.location.host}/admin/ws/live?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onmessage = (m) => {
      try {
        const data = JSON.parse(m.data);
        if (data._heartbeat) return;
        setEvents((prev) => [data, ...prev].slice(0, 200));
      } catch {}
    };
    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, []);

  return (
    <>
      <h1 className="page-title">
        Live feed
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 12, fontWeight: 500, color: connected ? "var(--green)" : "var(--text-faint)" }}>
          <span className={`pulse ${connected ? "" : "off"}`} />
          {connected ? "streaming" : "disconnected"}
        </span>
      </h1>
      <p className="page-sub">Real-time request events pushed over WebSocket.</p>

      <div className="panel">
        <div className="live-feed">
          {events.length === 0 && <div className="line" style={{ color: "#8f97ad" }}>waiting for events…</div>}
          {events.map((e) => (
            <div key={e.id} className="line">
              <span style={{ color: "#8f97ad" }}>{new Date(e.created_at).toLocaleTimeString()}</span>{" "}
              <span className="badge blue">{e.endpoint}</span>{" "}
              <span style={{ color: "#a78bfa" }}>{e.model}</span>{" "}
              <span className={`badge ${e.status_code < 400 ? "green" : "red"}`}>{e.status_code}</span>{" "}
              {e.cache_hit && <span className="badge green">cache</span>}{" "}
              {e.kv_warm && <span className="badge green">kv-warm</span>}{" "}
              {e.streamed && <span className="badge blue">stream</span>}{" "}
              {e.total_tokens > 0 && <span>{e.total_tokens} tok</span>}{" "}
              <span style={{ color: "#8f97ad" }}>{e.latency_ms.toFixed(0)} ms</span>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
