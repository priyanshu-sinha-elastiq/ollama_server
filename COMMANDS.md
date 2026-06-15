# Ollama Server — Command Reference

All commands used to set up and smoke-test the server. Base URL: `http://localhost:11435`.

Set your API key once:

```bash
export KEY="sk-oll-..."   # paste a key created via POST /admin/keys
```

---

## 1. Infrastructure (reusing Discover containers)

The server reuses the existing `discover-postgres` (port 5432) and `discover-redis` (valkey, port 6379) containers instead of the ones in `docker-compose.yml`.

```bash
# Check what's running
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}'

# Create the ollama role + database inside discover-postgres (one-time)
docker exec discover-postgres psql -U discover -d discover -c \
  "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ollama') THEN CREATE ROLE ollama LOGIN PASSWORD 'ollama'; END IF; END \$\$;"
docker exec discover-postgres psql -U discover -d discover -c \
  "CREATE DATABASE ollama_server OWNER ollama;"

# Verify connections
docker exec discover-postgres psql -U ollama -d ollama_server -c "SELECT current_user, current_database();"
docker exec discover-redis valkey-cli -a discover -n 1 ping
```

Resulting `.env` values:

```bash
DATABASE_URL=postgresql+asyncpg://ollama:ollama@localhost:5432/ollama_server
REDIS_URL=redis://:discover@localhost:6379/1   # db 1, discover uses db 0
```

```bash
# Generate a JWT secret for .env
openssl rand -hex 32
```

---

## 2. Ollama models

```bash
# List models on the Ollama daemon
curl -s http://localhost:11434/api/tags | python3 -c \
  "import json,sys; [print(m['name']) for m in json.load(sys.stdin)['models']]"

# Pull the models used in testing
ollama pull deepseek-r1:1.5b
ollama pull qwen3-embedding:0.6b
```

> Note: `*:cloud` models (e.g. `glm-5:cloud`, `kimi-k2.5:cloud`) require an Ollama
> subscription (`ollama signin`) — otherwise the upstream returns an `upstream_error`.

---

## 3. Health & discovery

```bash
curl -s http://localhost:11435/healthz

# List all endpoints from the OpenAPI spec
curl -s http://localhost:11435/openapi.json | python3 -c \
  "import json,sys; d=json.load(sys.stdin); [print(m.upper(), p) for p,ms in d['paths'].items() for m in ms]"

# List models through the proxy
curl -s http://localhost:11435/v1/models -H "Authorization: Bearer $KEY"
```

---

## 4. Admin

```bash
# Login (password from ADMIN_PASSWORD in .env) -> returns a JWT
curl -s -X POST http://localhost:11435/admin/login \
  -H 'Content-Type: application/json' -d '{"password":"admin"}'

# Create an API key (use the JWT from login)
curl -s -X POST http://localhost:11435/admin/keys \
  -H "Authorization: Bearer <JWT>" -H 'Content-Type: application/json' \
  -d '{"name":"dev-key"}'

# Stats / request log / batches
curl -s http://localhost:11435/admin/stats/overview -H "Authorization: Bearer <JWT>"
curl -s http://localhost:11435/admin/requests       -H "Authorization: Bearer <JWT>"
curl -s http://localhost:11435/admin/batches        -H "Authorization: Bearer <JWT>"

# Flush the response cache
curl -s -X POST http://localhost:11435/admin/cache/flush -H "Authorization: Bearer <JWT>"
```

---

## 5. Chat completions (sync)

```bash
curl -s -X POST http://localhost:11435/v1/chat/completions \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-r1:1.5b","messages":[{"role":"user","content":"Hi"}]}'
```

---

## 6. Chat completions (streaming, SSE)

```bash
# Raw stream
curl -sN -X POST http://localhost:11435/v1/chat/completions \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-r1:1.5b","messages":[{"role":"user","content":"Count from 1 to 5"}],"stream":true}'

# Assemble the stream into final text + stats
curl -sN -X POST http://localhost:11435/v1/chat/completions \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"deepseek-r1:1.5b","messages":[{"role":"user","content":"Count from 1 to 5"}],"stream":true}' \
| python3 -c "
import json,sys
text=''
for line in sys.stdin:
    line=line.strip()
    if not line.startswith('data: '): continue
    payload=line[6:]
    if payload=='[DONE]': break
    c=json.loads(payload)['choices'][0]['delta'].get('content')
    if c: text+=c
print(text)
"
```

Stream ends with `finish_reason: "stop"` and a `data: [DONE]` marker. Empty deltas at the
start are the model's `<think>` phase, stripped by the proxy.

---

## 7. Embeddings

```bash
curl -s -X POST http://localhost:11435/v1/embeddings \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"qwen3-embedding:0.6b","input":"The quick brown fox"}'
```

---

## 8. Batch API — chat

```bash
# Create (returns a batch id, status "validating")
curl -s -X POST http://localhost:11435/v1/batches \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' -d '{
  "endpoint": "/v1/chat/completions",
  "input": [
    {"custom_id": "req-1", "url": "/v1/chat/completions", "body": {"model": "deepseek-r1:1.5b", "messages": [{"role": "user", "content": "Capital of France?"}]}},
    {"custom_id": "req-2", "url": "/v1/chat/completions", "body": {"model": "deepseek-r1:1.5b", "messages": [{"role": "user", "content": "What is 10*10?"}]}},
    {"custom_id": "req-3", "url": "/v1/chat/completions", "body": {"model": "deepseek-r1:1.5b", "messages": [{"role": "user", "content": "Largest ocean?"}]}}
  ],
  "metadata": {"test": "batch-smoke-test"}
}'

# Poll status until "completed"
BATCH=batch_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
curl -s http://localhost:11435/v1/batches/$BATCH -H "Authorization: Bearer $KEY"

# Fetch results: {"id": ..., "output": [{custom_id, response: {status_code, body}}, ...]}
curl -s http://localhost:11435/v1/batches/$BATCH/output -H "Authorization: Bearer $KEY"

# Cancel a running batch
curl -s -X POST http://localhost:11435/v1/batches/$BATCH/cancel -H "Authorization: Bearer $KEY"
```

---

## 9. Batch API — embeddings

```bash
# Single-string and array inputs both work
curl -s -X POST http://localhost:11435/v1/batches \
  -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' -d '{
  "endpoint": "/v1/embeddings",
  "input": [
    {"custom_id": "emb-1", "url": "/v1/embeddings", "body": {"model": "qwen3-embedding:0.6b", "input": "The quick brown fox jumps over the lazy dog"}},
    {"custom_id": "emb-2", "url": "/v1/embeddings", "body": {"model": "qwen3-embedding:0.6b", "input": "Machine learning is a subset of artificial intelligence"}},
    {"custom_id": "emb-3", "url": "/v1/embeddings", "body": {"model": "qwen3-embedding:0.6b", "input": ["Paris is in France", "Tokyo is in Japan"]}}
  ],
  "metadata": {"test": "batch-embeddings"}
}'

# Poll + fetch output same as chat batches (vectors are 1024-dim for qwen3-embedding:0.6b)
```

---

## 10. WebSocket — admin live feed

`/admin/ws/live` pushes one JSON event per API request (via Redis pub/sub) and a
`{"_heartbeat":true}` every ~15s. Auth is the admin JWT passed as a `?token=` query param —
invalid tokens are rejected with HTTP 403.

```bash
.venv/bin/python - <<'EOF'
import asyncio, json, urllib.request, websockets

req = urllib.request.Request("http://localhost:11435/admin/login",
    data=json.dumps({"password": "admin"}).encode(),
    headers={"Content-Type": "application/json"}, method="POST")
token = json.load(urllib.request.urlopen(req))["access_token"]

async def main():
    async with websockets.connect(f"ws://localhost:11435/admin/ws/live?token={token}") as ws:
        print("connected — now make API requests in another terminal")
        while True:
            d = json.loads(await ws.recv())
            if not d.get("_heartbeat"):
                print(json.dumps(d, indent=2))

asyncio.run(main())
EOF
```

Sample live event:

```json
{"id": "...", "api_key_id": "...", "endpoint": "chat.completions", "model": "deepseek-r1:1.5b",
 "status_code": 200, "cache_hit": false, "streamed": false, "kv_warm": true,
 "keep_alive": "10m", "prompt_tokens": 7, "...": "..."}
```

---

## Smoke-test results (2026-06-11)

| Feature | Status |
|---|---|
| Auth (API key) | ✅ invalid keys rejected, valid key accepted |
| Chat completions (sync) | ✅ |
| Chat completions (stream) | ✅ 205 chunks, `[DONE]` terminator |
| Embeddings | ✅ 1024-dim vectors |
| Batch — chat | ✅ 3/3 completed |
| Batch — embeddings | ✅ 3/3 completed, mixed string/array input |
| WebSocket (`/admin/ws/live`) | ✅ live event + heartbeat received; bad token → 403 |
