import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { setToken, setUser } from "../api";

export default function Login() {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  async function submit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const resp = await fetch("/admin/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!resp.ok) {
        setError("Invalid credentials");
        return;
      }
      const { token, user } = await resp.json();
      setToken(token);
      setUser(user);
      navigate("/");
    } catch (err: any) {
      setError(err?.message ?? "Login failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-wrap">
      <div className="login-orb o1" />
      <div className="login-orb o2" />
      <div className="login">
        <div className="brand-mark">⌬</div>
        <h1>Ollama Control Deck</h1>
        <p className="login-sub">Sign in to your analytics console</p>
        <form onSubmit={submit}>
          <div className="row">
            <input
              className="input"
              placeholder="Username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
            />
          </div>
          <div className="row">
            <input
              className="input"
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              autoFocus
            />
          </div>
          {error && <p style={{ color: "var(--red)", fontSize: 13 }}>{error}</p>}
          <button className="btn" type="submit" disabled={loading || !password || !username} style={{ width: "100%" }}>
            {loading ? "Authenticating…" : "Sign in →"}
          </button>
        </form>
      </div>
    </div>
  );
}
