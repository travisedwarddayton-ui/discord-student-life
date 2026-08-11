"""The only module that touches the lakehouse.

Two invariants it enforces on behalf of everything above it:

  * **Tenant isolation.** No read or write path accepts a blank tenant_id, and
    every query is filtered by it. One student's upload can never surface in
    another's answer, and the check lives here rather than in each caller.
  * **Idempotency.** A document is identified by the sha256 of its bytes, so
    re-uploading the same file converges instead of duplicating. Re-ingesting
    replaces that document's chunks wholesale rather than appending.
"""
from __future__ import annotations

import datetime as dt
import hashlib

import lancedb
import pyarrow as pa

from . import config


class TenantRequired(Exception):
    """Raised instead of silently querying across every tenant."""


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def content_id(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _require(tenant_id: str) -> str:
    if not tenant_id or not tenant_id.strip():
        raise TenantRequired("tenant_id is mandatory on every lakehouse operation")
    return tenant_id.strip()


DOCUMENTS = pa.schema([
    ("doc_id", pa.string()),        # sha256 of the raw bytes
    ("tenant_id", pa.string()),     # discord user id, or guild:channel for shared
    ("filename", pa.string()),
    ("mime", pa.string()),
    ("bytes_len", pa.int64()),
    ("pages", pa.int64()),
    ("chunk_count", pa.int64()),
    ("status", pa.string()),        # pending | ready | failed
    ("detail", pa.string()),        # human-readable reason when status=failed
    ("verify_score", pa.float32()),
    ("chunk_chars", pa.int64()),    # settled chunking params, for reproducibility
    ("chunk_overlap", pa.int64()),
    ("created_at", pa.string()),
    ("updated_at", pa.string()),
])

CHUNKS = pa.schema([
    ("chunk_id", pa.string()),
    ("doc_id", pa.string()),
    ("tenant_id", pa.string()),
    ("filename", pa.string()),      # denormalised so a citation needs no join
    ("ordinal", pa.int64()),
    ("page", pa.int64()),
    ("text", pa.string()),
    ("vector", pa.list_(pa.float32(), config.EMBED_DIM)),
    ("created_at", pa.string()),
])

JOBS = pa.schema([
    ("job_id", pa.string()),
    ("doc_id", pa.string()),
    ("tenant_id", pa.string()),
    ("node", pa.string()),          # last graph node entered
    ("attempt", pa.int64()),
    ("status", pa.string()),        # running | done | failed
    ("detail", pa.string()),
    ("updated_at", pa.string()),
])

CATALOG = pa.schema([
    ("entity", pa.string()), ("layer", pa.string()), ("status", pa.string()),
    ("implemented_by", pa.string()), ("grain", pa.string()), ("role", pa.string()),
    ("answers", pa.string()), ("gotchas", pa.string()), ("row_count", pa.int64()),
])

_SCHEMAS = {
    config.T_DOCUMENTS: DOCUMENTS,
    config.T_CHUNKS: CHUNKS,
    config.T_JOBS: JOBS,
    config.T_CATALOG: CATALOG,
}

_db = None


def db():
    global _db
    if _db is None:
        config.LANCE_DIR.mkdir(parents=True, exist_ok=True)
        config.STAGING_DIR.mkdir(parents=True, exist_ok=True)
        _db = lancedb.connect(str(config.LANCE_DIR))
    return _db


def table(name: str):
    conn = db()
    if name not in conn.table_names():
        conn.create_table(name, schema=_SCHEMAS[name])
    return conn.open_table(name)


def _escape(value: str) -> str:
    return value.replace("'", "''")


# --- documents ---------------------------------------------------------------

def get_document(tenant_id: str, doc_id: str) -> dict | None:
    tenant_id = _require(tenant_id)
    rows = (
        table(config.T_DOCUMENTS)
        .search()
        .where(f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'")
        .limit(1)
        .to_list()
    )
    return rows[0] if rows else None


def upsert_document(row: dict) -> None:
    tenant_id = _require(row["tenant_id"])
    t = table(config.T_DOCUMENTS)
    t.delete(f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(row['doc_id'])}'")
    t.add([row])


def list_documents(tenant_id: str) -> list[dict]:
    tenant_id = _require(tenant_id)
    rows = (
        table(config.T_DOCUMENTS)
        .search()
        .where(f"tenant_id = '{_escape(tenant_id)}'")
        .limit(1000)
        .to_list()
    )
    return sorted(rows, key=lambda r: r.get("created_at") or "", reverse=True)


def delete_document(tenant_id: str, doc_id: str) -> None:
    tenant_id = _require(tenant_id)
    scope = f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'"
    table(config.T_CHUNKS).delete(scope)
    table(config.T_DOCUMENTS).delete(scope)


# --- chunks ------------------------------------------------------------------

def replace_chunks(tenant_id: str, doc_id: str, rows: list[dict]) -> None:
    """Delete-then-add, so a re-ingest converges rather than accumulating."""
    tenant_id = _require(tenant_id)
    t = table(config.T_CHUNKS)
    t.delete(f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'")
    if rows:
        t.add(rows)


def search_chunks(tenant_id: str, vector: list[float], k: int,
                  doc_ids: list[str] | None = None) -> list[dict]:
    tenant_id = _require(tenant_id)
    t = table(config.T_CHUNKS)
    if t.count_rows() == 0:
        return []
    where = f"tenant_id = '{_escape(tenant_id)}'"
    if doc_ids:
        joined = ", ".join(f"'{_escape(d)}'" for d in doc_ids)
        where += f" AND doc_id IN ({joined})"
    return (
        t.search(vector)
        .where(where, prefilter=True)
        .limit(k)
        .to_list()
    )


# --- jobs --------------------------------------------------------------------

def record_job(job_id: str, doc_id: str, tenant_id: str, node: str,
               attempt: int, status: str, detail: str = "") -> None:
    tenant_id = _require(tenant_id)
    t = table(config.T_JOBS)
    t.delete(f"job_id = '{_escape(job_id)}'")
    t.add([{
        "job_id": job_id, "doc_id": doc_id, "tenant_id": tenant_id,
        "node": node, "attempt": attempt, "status": status,
        "detail": detail[:2000], "updated_at": now(),
    }])


def get_job(job_id: str) -> dict | None:
    rows = table(config.T_JOBS).search().where(f"job_id = '{_escape(job_id)}'").limit(1).to_list()
    return rows[0] if rows else None


# --- catalog -----------------------------------------------------------------

_CATALOG_ROWS = [
    dict(entity=config.T_DOCUMENTS, layer="core", status="live",
         implemented_by="accelerator-rag/app/store.py", grain="one row per uploaded file per tenant",
         role="registry of user-uploaded source documents",
         answers="what has this user uploaded; did ingest succeed; how well did it verify",
         gotchas="doc_id is sha256 of raw bytes, so the same file re-uploaded is the same row"),
    dict(entity=config.T_CHUNKS, layer="core", status="live",
         implemented_by="accelerator-rag/app/store.py", grain="one row per retrievable passage",
         role="vector index the answering graph retrieves from",
         answers="which passage supports an answer, and on which page",
         gotchas=f"vector is {config.EMBED_DIM}-dim {config.EMBED_MODEL}; ALWAYS filter tenant_id or you cross users"),
    dict(entity=config.T_JOBS, layer="ops", status="live",
         implemented_by="accelerator-rag/app/store.py", grain="one row per ingest run",
         role="ingest progress and resumability",
         answers="where did this ingest get to; why did it fail",
         gotchas="node holds the last graph node entered, not the next one"),
]


def refresh_catalog() -> None:
    """Rebuild the tenant catalog so catalog-first navigation works here too."""
    counts = {}
    conn = db()
    for name in (config.T_DOCUMENTS, config.T_CHUNKS, config.T_JOBS):
        counts[name] = table(name).count_rows() if name in conn.table_names() else 0
    t = table(config.T_CATALOG)
    t.delete("entity IS NOT NULL")
    t.add([{**row, "row_count": counts.get(row["entity"], 0)} for row in _CATALOG_ROWS])
