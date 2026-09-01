# CADS-DEMO-harness-memory

A read-only demo frontend for the `harness-memory` service (`scimbe/CADS-agent-marketplace#39`) — a
shared store of past **prompt + harness-candidate attempts** (what was tried, in what harness
configuration, and how well it scored), so future generations across the demo portfolio can be informed
by what has/hasn't worked before instead of every generation starting cold.

**Distinct from #33** (a plain RAG chat/context-memory cache). Do not confuse the two.

## What this repo does and does not do

- Reads the real SQLite file `harness-memory` itself writes (`cads_marketplace_harness_memory_data`
  Docker volume), mounted **read-only**, to show real stored entries — there is no list/browse endpoint
  on the service itself, so this is the only way to show them without inventing one.
- Calls the real, live `POST /search` endpoint of `harness-memory` (loopback, `127.0.0.1:8788`) using a
  *stored entry's own real embedding* as the query, to prove the retrieval pipeline genuinely works.
- Never writes to the corpus and never touches `crates/harness-memory`'s own storage/scoring logic.
- Does **not** implement free-text semantic search. See "Why no free-text search yet" below — faking it
  with a made-up vector would silently return meaningless results.
- `static/index.html` is a static, dependency-free DE/EN page (client-side `data-i18n` swap, no backend
  i18n) with dark-first styling and a light `@media (prefers-color-scheme)` override, matching this
  portfolio's standard look — same pattern as the GovData/tutorials-showcase demos, not reinvented here.

## Real API surface (verified from source, `crates/harness-memory/src/lib.rs` + `db.rs`)

- `POST /entries` — bearer-auth write (`Authorization: Bearer <HARNESS_MEMORY_WRITE_TOKEN>`). Body:
  `{prompt, harness_config (arbitrary JSON), quality_score (0.0-1.0), outcome, task_embedding}`.
- `POST /search` — unauthenticated. Body: `{task_embedding, top_k (default 10, capped at 100)}`. Brute-
  force cosine similarity over every stored entry whose embedding has the *same dimensionality* as the
  query; mismatched-dimension rows are silently skipped (lets the embedding model change over time).
- No list/stats/get-by-id endpoint exists.

## Why no free-text search yet

`/search` only accepts an already-computed embedding vector — turning free text into that vector needs
an embedding model producing vectors in the *same space* as what's stored. Investigated on this host
(2026-08-31), in scope:

- `litellm-proxy` (this project's shared LLM gateway): **no embedding model configured** at all.
- `devsystem_embedding` (CADS-devsystem's channel-mediated embedding role): real, but requires
  broker/relay/grant channel credentials this task was not authorized to provision.
- `fastembed`/BGE-small (used by the separate `CADS-DEMO-distributed-rag` / #33): exists only in that
  demo's own Python venv, produces 384-dim vectors — doesn't match this store's real entry (64-dim, a
  smoke-test placeholder, not a real embedding model's output).
- `engram-bge-m3` (a live `BAAI/bge-m3` embedding server, found running on this host): belongs to a
  **completely unrelated project** (`/home/becke/git/magic/infrastructure`), sits on an isolated internal
  Docker network with no published port. Depending on another project's private infrastructure here would
  be an out-of-scope coupling this task doesn't own.

Given that, this demo shows the real stored corpus and a genuine live round-trip through `/search`
instead of fabricating semantic search that isn't actually wireable in scope.

## Run it

```bash
docker compose up --build
curl -s http://127.0.0.1:8791/health
curl -s http://127.0.0.1:8791/api/entries
```

`network_mode: host` is deliberate: `harness-memory` is published only on the host's `127.0.0.1:8788`
(loopback-only), which a normal bridge-networked container cannot reach (a socket bound to `127.0.0.1`
does not accept traffic arriving via the docker bridge gateway). Because host networking bypasses
compose's `ports:` mapping, the loopback-only boundary is enforced by `DEMO_HOST=127.0.0.1` in `app.py`'s
own `uvicorn` bind — do not change that without re-deriving whether it's still loopback-only.

## Scope

Loopback-only. No public hostname/tunnel provisioned. No changes to `harness-memory`'s own crate. The
`harness-memory` service itself currently runs from `scimbe/CADS-agent-marketplace#44`, still an open
(unmerged) PR as of this writing — this frontend reads whatever that deployment currently has, which
today is a single real entry recorded by the `codereview` VS Code extension's opt-in integration.
