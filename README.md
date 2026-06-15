# ollama-server

OpenAI-compatible proxy in front of a real Ollama daemon. Adds:

- **Response TTL caching** of chat completions and embeddings (Redis, per-request override)
- **KV cache control** — `keep_alive` per key & per request, optional `X-Session-ID` pinning, dashboard "kv-warm rate" so you can see how often the model + transformer KV cache are still resident
- **Batch processing** — sync (arrays in `/v1/embeddings`) **and** async jobs (`/v1/batches`, OpenAI-style)
- **Live streaming** — SSE for chat, smart cache replay as streaming if a hit
- **API keys** with rate limits, monthly token quotas, model allowlists, per-key cache + keep_alive defaults
- **Web dashboard** — per-key analytics, model usage, latency, cache hit rate, KV-warm rate, request drill-down, live websocket feed
- **OpenAI-compatible API** — drop-in for any client (OpenAI SDK, LangChain, LlamaIndex, Discover…)

## Quickstart

```bash
# 1. Start dependencies (Postgres + Redis) — uses non-conflicting ports
docker compose up -d postgres redis

# 2. Ollama daemon must be running (default localhost:11434)
ollama serve

# 3. Backend
cp .env.example .env
uv sync          # or: pip install -e .
source .venv/bin/activate
uvicorn app.main:app --reload --port 11435

# 4. Frontend
cd web && npm install && npm run dev
# Open http://localhost:5173
```

Sign in to the dashboard with the password from `.env` (`ADMIN_PASSWORD`, default `admin`). Create an API key, copy the `sk-oll-...` value — it's shown once.

## Use it like OpenAI

```python
from openai import OpenAI
client = OpenAI(api_key="sk-oll-...", base_url="http://localhost:11435/v1")

# Streaming chat
stream = client.chat.completions.create(
    model="llama3.1",
    messages=[{"role": "user", "content": "Hello"}],
    stream=True,
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="")

# Batch embeddings (sync, array input)
emb = client.embeddings.create(model="nomic-embed-text", input=["hello", "world"])
```

### Async batch job (OpenAI Batch API style)

```bash
curl -X POST http://localhost:11435/v1/batches \
  -H "Authorization: Bearer sk-oll-..." \
  -H "Content-Type: application/json" \
  -d '{
    "input": [
      {"custom_id": "1", "method": "POST", "url": "/v1/chat/completions",
       "body": {"model": "llama3.1", "messages": [{"role":"user","content":"a"}]}},
      {"custom_id": "2", "method": "POST", "url": "/v1/chat/completions",
       "body": {"model": "llama3.1", "messages": [{"role":"user","content":"b"}]}}
    ]
  }'
# returns: {"id":"batch_...", "status":"validating", ...}

# Poll status:
curl http://localhost:11435/v1/batches/batch_... \
  -H "Authorization: Bearer sk-oll-..."

# Fetch output (JSONL of {custom_id, response, error}):
curl http://localhost:11435/v1/batches/batch_.../output \
  -H "Authorization: Bearer sk-oll-..."
```

### Cache control headers

| Header | Effect |
|---|---|
| `X-Cache-TTL: 60` | Cache this response for 60s (response cache) |
| `X-Cache-TTL: 0` | Bypass response cache for this request |
| `X-Keep-Alive: 30m` | Tell Ollama to keep the model + KV cache resident for 30m after this request |
| `X-Keep-Alive: -1` | Keep loaded forever (until explicit unload) |
| `X-Keep-Alive: 0` | Unload model immediately after request |
| `X-Session-ID: abc123` | Track multi-turn conversations as a unit; surfaces KV warmth per session in the dashboard |
| `X-Num-Ctx: 8192` | Per-request context window override (sets Ollama `options.num_ctx`, which sizes the KV cache) |

Per-key defaults are set in the dashboard.

### KV cache explained

There are **two** caches in play, and the dashboard tracks both separately:

| What | Lives in | What it skips |
|---|---|---|
| **Response cache** (this proxy) | Redis, TTL-keyed by `(model, messages, params)` | Skips the model call entirely on a hit; replays as SSE if `stream=true` |
| **KV cache** (Ollama / transformer) | VRAM on the box running `ollama serve` | Lets a new request skip prefill for shared prompt prefix and keeps the model loaded |

You don't manage Ollama's KV cache directly, but you control its **lifetime** with `keep_alive`. The proxy:

1. Forwards your `keep_alive` (header or key default) on every `/api/chat` and `/api/embed` call.
2. Tracks last-seen timestamps per `(model, session_id)` in Redis. A request is recorded as `kv_warm: true` if the same model+session was hit within `KV_WARM_WINDOW_SECONDS` (default 600s).
3. The response header `X-KV-Warm: true|false` tells clients whether prefill was likely reused.

**To quantize the KV cache itself** (saves VRAM, lets you serve longer contexts), set on the **Ollama daemon** (not this server) before `ollama serve`:

```bash
export OLLAMA_FLASH_ATTENTION=1   # required prerequisite
export OLLAMA_KV_CACHE_TYPE=q8_0  # or q4_0 for more aggressive compression
ollama serve
```

Then in this proxy, document which quantization you're running — the dashboard's KV warmth metric is unchanged.

### Multi-turn conversations

For chat sessions you want Ollama to keep prefill warm across, send the same `X-Session-ID` on each turn:

```python
import uuid
session = str(uuid.uuid4())
for turn in turns:
    resp = client.chat.completions.create(
        model="llama3.1",
        messages=turn["messages"],
        extra_headers={"X-Session-ID": session, "X-Keep-Alive": "30m"},
    )
```

The dashboard will show those turns as `kv-warm` and you'll see the latency drop on turn 2+ (no model load, no full prompt prefill).

## Endpoints

```
POST  /v1/chat/completions      Streaming + non-streaming, cache-aware
POST  /v1/embeddings            Single string or array; per-item cache
GET   /v1/models                Filtered by key's allowed_models
POST  /v1/batches               Submit async batch job
GET   /v1/batches/{id}          Retrieve job status
GET   /v1/batches/{id}/output   Retrieve results (JSONL)
POST  /v1/batches/{id}/cancel   Cancel pending job

POST  /admin/login              Admin password → JWT
GET   /admin/keys               List API keys
POST  /admin/keys               Create a key (returns full key once)
PATCH /admin/keys/{id}          Update quotas/scopes
DELETE /admin/keys/{id}         Delete key
GET   /admin/stats/overview
GET   /admin/stats/timeseries
GET   /admin/stats/by-model
GET   /admin/stats/by-key
GET   /admin/requests           Paged request log
GET   /admin/requests/{id}      Full request/response drill-down
GET   /admin/batches            All batch jobs
WS    /admin/ws/live?token=...  Live request feed
POST  /admin/cache/flush        Drop all cached entries
```

## Using from the Discover project

ollama-server speaks the OpenAI protocol, so use Discover's **OpenAI-API-Compatible** provider, not the native Ollama one. That way you get caching + batching + analytics for free.

1. **Create a key** in the dashboard. Copy `sk-oll-...`.
2. **Add the model** in Discover → Settings → Model Providers → *OpenAI-API-Compatible*:
   - Model name: `llama3.1` (or whatever you've pulled in Ollama)
   - Base URL: `http://host.docker.internal:11435/v1` (or your host)
   - API key: `sk-oll-...`
3. **Use it in any pipeline** — Discover's retrieval / generate / categorize components will route through ollama-server. Every call is cached, logged, and counted against the key's quota.

If you'd rather avoid the UI step, you can add a permanent factory entry by editing `conf/llm_factories.json` in Discover with a new provider that points `base_url` at ollama-server. The provider class to subclass is the OpenAI-compatible one in `rag/llm/`.

### Why this is worth doing for Discover

- **Cache hit rate on embeddings is huge.** Re-indexing or re-querying the same docs repeats identical embedding calls; the per-item cache makes those free.
- **Live request feed** while debugging a flow shows exactly what Discover is sending to the model.
- **Per-key quotas** let you split Discover environments (dev / staging / prod) without sharing one big tap.

## Configuration reference

See `.env.example`. Notable knobs:

| Var | Default | Notes |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Upstream daemon |
| `DATABASE_URL` | local Postgres on 5433 | Different port from Discover's Postgres to avoid clashes |
| `REDIS_URL` | local Redis on 6380 | Same reason |
| `CACHE_DEFAULT_TTL` | `3600` | seconds; 0 disables response caching server-wide |
| `DEFAULT_KEEP_ALIVE` | `10m` | Default Ollama `keep_alive` if neither header nor key sets it |
| `KV_WARM_WINDOW_SECONDS` | `600` | A request counts as `kv_warm` if same `(model, session)` seen within this window |
| `ADMIN_PASSWORD` | `admin` | **Change before exposing** |
| `JWT_SECRET` | `change-me…` | HMAC key for admin tokens |

## Production

```bash
docker compose --profile full up -d --build
```

This brings up Postgres, Redis, and the API. Point `OLLAMA_BASE_URL` at wherever Ollama is running (use `host.docker.internal` on Mac/Windows). The frontend can be served from any static host; `npm run build` outputs `web/dist/`.

## Notes / known gaps

- Request bodies over ~8KB are stored truncated in the analytics DB (full body is still cached in Redis if cacheable).
- Tools/function calling is forwarded through to Ollama; not all Ollama models support it.
- `tiktoken` is used for token counting when upstream doesn't report token counts (e.g. mid-stream); it'll be an approximation for non-OpenAI tokenizers but the *trend* is right.
- The async batch worker is a single background coroutine inside the API process. For high volume, run a separate worker process — the entrypoint is `app.batch.worker.batch_worker_loop`.
