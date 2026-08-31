"""CADS-DEMO-harness-memory: a read-only demo frontend for the harness-memory service
(marketplace#39) -- a shared store of past prompt+harness-candidate attempts (what was
tried, in what harness config, how well it scored) that other demos in the portfolio can
learn from instead of every generation starting cold.

This process never writes to harness-memory's own corpus and never touches its
storage/scoring logic (`crates/harness-memory` in CADS-agent-marketplace). It:

- reads the *same* SQLite file harness-memory itself writes, mounted read-only from the
  shared `cads_marketplace_harness_memory_data` Docker volume, to show real stored
  entries; and
- calls harness-memory's own live `POST /search` endpoint (loopback-only) using a
  *stored entry's own real embedding* as the query vector, to prove the retrieval
  pipeline genuinely works end-to-end -- not a fabricated response.

Free-text semantic search is deliberately NOT implemented here: no embedding endpoint
in harness-memory's own vector space is available in scope (see README.md "Why no
free-text search yet"). Faking it with a made-up vector would silently return
meaningless results, so the UI only offers the real thing: re-running a real stored
entry's real embedding against the real live endpoint.
"""

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

DB_PATH = os.environ.get("HARNESS_MEMORY_DB_PATH", "/data/harness-memory.sqlite")
SEARCH_URL = os.environ.get("HARNESS_MEMORY_SEARCH_URL", "http://127.0.0.1:8788/search")
STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="CADS-DEMO-harness-memory", version="0.1.0")


def _read_db():
    """Opens the shared SQLite file read-only via a URI (never risks a write against the
    real corpus even if a bug were introduced later) and returns rows oldest-first id."""
    uri = f"file:{DB_PATH}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT id, prompt, harness_config, quality_score, outcome, "
            "length(task_embedding) AS embedding_bytes, created_at FROM entries ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


def _read_embedding(entry_id: int) -> Optional[list[float]]:
    import struct

    uri = f"file:{DB_PATH}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        row = conn.execute("SELECT task_embedding FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            return None
        blob: bytes = row[0]
        n = len(blob) // 4
        return list(struct.unpack(f"<{n}f", blob))
    finally:
        conn.close()


def _entry_json(row: sqlite3.Row) -> dict:
    import json as _json

    return {
        "id": row["id"],
        "prompt": row["prompt"],
        "harness_config": _json.loads(row["harness_config"]),
        "quality_score": row["quality_score"],
        "outcome": row["outcome"],
        "embedding_dims": row["embedding_bytes"] // 4,
        "created_at": datetime.fromtimestamp(row["created_at"], tz=timezone.utc).isoformat(),
    }


@app.get("/", response_class=HTMLResponse)
async def index():
    return (STATIC_DIR / "index.html").read_text()


@app.get("/health")
async def health():
    try:
        rows = _read_db()
        db_ok = True
        count = len(rows)
        dims = sorted({r["embedding_bytes"] // 4 for r in rows})
    except sqlite3.Error as e:
        db_ok = False
        count = 0
        dims = []
        db_error = str(e)
    search_reachable = False
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.post(SEARCH_URL, json={"task_embedding": [1.0], "top_k": 1})
            search_reachable = r.status_code == 200
    except httpx.HTTPError:
        search_reachable = False
    resp = {
        "db_reachable": db_ok,
        "entries_count": count,
        "embedding_dims_seen": dims,
        "harness_memory_search_reachable": search_reachable,
    }
    if not db_ok:
        resp["db_error"] = db_error
    return resp


@app.get("/api/entries")
async def list_entries():
    try:
        rows = _read_db()
    except sqlite3.Error as e:
        raise HTTPException(status_code=503, detail=f"could not read harness-memory db: {e}")
    return [_entry_json(r) for r in rows]


class SearchDemoRequest(BaseModel):
    entry_id: int
    top_k: int = 10


@app.post("/api/search-demo")
async def search_demo(body: SearchDemoRequest):
    """Re-runs a real stored entry's own real embedding through harness-memory's live
    `/search` endpoint and returns the genuine response -- proves the retrieval pipeline
    actually works, without fabricating a free-text-to-embedding path that doesn't exist
    in scope. See module docstring / README.md."""
    embedding = _read_embedding(body.entry_id)
    if embedding is None:
        raise HTTPException(status_code=404, detail=f"no stored entry with id {body.entry_id}")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(SEARCH_URL, json={"task_embedding": embedding, "top_k": body.top_k})
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"harness-memory /search unreachable: {e}")
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail=f"harness-memory /search returned {r.status_code}: {r.text}")
    return {"query_entry_id": body.entry_id, "query_embedding_dims": len(embedding), "results": r.json()}


if __name__ == "__main__":
    import uvicorn

    # Loopback-only by default, matching this demo's scope (no public hostname/tunnel yet).
    # network_mode: host in docker-compose.yml means this bind is the real safety boundary,
    # not the compose `ports:` section (which host networking ignores).
    uvicorn.run(app, host=os.environ.get("DEMO_HOST", "127.0.0.1"), port=int(os.environ.get("DEMO_PORT", "8791")))
