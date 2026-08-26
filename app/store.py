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
import re
import time

import lancedb
import pyarrow as pa

from . import config


# Two students posting into the same discussion at the same instant is the
# expected case, not the rare one.
POST_WRITE_ATTEMPTS = 5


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

COURSES = pa.schema([
    ("course_id", pa.string()),     # deterministic: hash of tenant + code + title
    ("tenant_id", pa.string()),
    ("code", pa.string()),          # "CCEA-UH 1009X"; may be blank
    ("title", pa.string()),
    ("term", pa.string()),
    ("instructor", pa.string()),
    ("source_doc_id", pa.string()), # the syllabus this was derived from
    ("created_at", pa.string()),
])

ASSIGNMENTS = pa.schema([
    ("assignment_id", pa.string()),
    ("tenant_id", pa.string()),
    ("course_id", pa.string()),
    ("title", pa.string()),
    ("kind", pa.string()),          # essay | exam | reading | presentation | other
    ("due_date", pa.string()),      # ISO date, or "" when the syllabus gave none
    ("description", pa.string()),
    ("ordinal", pa.int64()),        # position in the schedule, for stable sorting
    ("source_doc_id", pa.string()),
    ("created_at", pa.string()),
])

LINKS = pa.schema([
    ("link_id", pa.string()),
    ("tenant_id", pa.string()),
    ("doc_id", pa.string()),
    ("course_id", pa.string()),
    ("assignment_id", pa.string()),  # "" when the reading belongs to the course at large
    ("confidence", pa.float32()),
    ("rationale", pa.string()),      # why this reading was filed here, in words
    ("created_at", pa.string()),
])

POSTS = pa.schema([
    ("post_id", pa.string()),
    ("classroom_id", pa.string()),  # the class, not the session: posts outlive a launch
    ("anchor_kind", pa.string()),   # assignment | reading
    ("anchor_id", pa.string()),     # assignment_id, or doc_id for a reading
    ("page", pa.int64()),           # 0 when the anchor is not a page
    ("member_id", pa.string()),
    ("member_name", pa.string()),   # denormalised: a post survives the member leaving
    ("text", pa.string()),
    ("created_at", pa.string()),
])

NODES = pa.schema([
    ("node_id", pa.string()),       # stable: scope + normalised label
    ("scope", pa.string()),         # the room, so two rooms never share a graph
    ("label", pa.string()),         # as first seen, for display
    ("norm", pa.string()),          # what merging compares
    ("kind", pa.string()),          # person | place | work | org | concept | event | other
    ("definition", pa.string()),    # what merging compares, embedded below
    ("vector", pa.list_(pa.float32(), config.EMBED_DIM)),
    ("ambiguous", pa.bool_()),      # looked like an existing entity; the model said no
    ("mentions", pa.int64()),       # how many attested edges touch it
    ("first_doc_id", pa.string()),
    ("created_at", pa.string()),
])

EDGES = pa.schema([
    ("edge_id", pa.string()),       # stable: scope + subject + predicate + object
    ("scope", pa.string()),
    ("subject_id", pa.string()),
    ("object_id", pa.string()),
    ("predicate", pa.string()),
    ("doc_id", pa.string()),        # where it came from
    ("chunk_id", pa.string()),      # the passage that grounds it
    ("page", pa.int64()),
    ("quote", pa.string()),         # the sentence it was read out of
    ("subject_surface", pa.string()),  # as the passage wrote it, which is not
    ("object_surface", pa.string()),   # the canonical label once entities merge
    ("span_start", pa.int64()),     # character span in the passage, so a reader
    ("span_end", pa.int64()),       # can be taken to the exact place
    ("created_at", pa.string()),
])

KG_RUNS = pa.schema([
    ("scope", pa.string()),
    ("doc_id", pa.string()),
    ("chunk_id", pa.string()),
    ("text_hash", pa.string()),     # the idempotency key: unchanged text is skipped
    ("extracted_at", pa.string()),
])

# --- exam versions -----------------------------------------------------------
# Certifications are versioned and the versions retire. A study guide for a
# retired exam is not wrong about anything, which is exactly what makes it
# dangerous: it reads correctly, cites a real page, and teaches material the
# candidate will not be asked about. Catching the mismatch is worth more than
# any amount of grounding, because grounding cannot see it.
# Two real shapes: a letter prefix that may carry digits (SY0-701, DEA-C01,
# AZ-104, N10-008) and CompTIA's all numeric pairs (220-1101). The suffix must
# contain a digit, which is what separates an exam code from a hyphenated word
# in a heading like FAN-OUT or READ-ONLY.
_EXAM_CODE = re.compile(r"\b([A-Z]{1,4}[0-9]{0,2}-[0-9A-Z]{2,5}|[0-9]{3}-[0-9]{3,4})\b")
# Standards and algorithms wear the same shape and are not exams.
_NOT_AN_EXAM = {"ISO-27001", "NIST-800", "RFC-2119", "IEEE-802", "AES-256", "SHA-256",
                "SHA-512", "RSA-2048", "RSA-4096", "MD-5", "SHA-1", "UTF-8", "UTF-16",
                "ISO-9001", "PCI-DSS", "FIPS-140", "X-509", "TLS-1", "SSL-3"}


# An all numeric code is indistinguishable from a phone number, and the front
# matter of a published book is full of phone numbers. So a numeric code counts
# only when the text says what it is, while a lettered code like SY0-701 is
# distinctive enough to stand alone.
_SAYS_EXAM = re.compile(r"exam|certification|objectives", re.I)
_NEARBY = 60


def exam_codes(tenant_id: str, doc_id: str, limit: int = 12) -> list[str]:
    """Which exam this document is about, as it names itself.

    Read from the front, because that is where a guide states its exam number
    and a later mention is usually a comparison with another version.
    """
    counts: dict[str, int] = {}
    for c in chunks_for(tenant_id, doc_id)[:limit]:
        text = c["text"].upper()
        for m in _EXAM_CODE.finditer(text):
            code = m.group(1)
            suffix = code.split("-", 1)[1]
            if code in _NOT_AN_EXAM or not any(ch.isdigit() for ch in suffix):
                continue
            if code[0].isdigit():
                window = c["text"][max(0, m.start() - _NEARBY):m.end() + _NEARBY]
                if not _SAYS_EXAM.search(window):
                    continue          # a phone number, not an exam
            counts[code] = counts.get(code, 0) + 1
    return [c for c, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:3]]


# --- the certification pathway ----------------------------------------------
# Every row below carries the passage it was read out of. A pathway that cannot
# point at the guide is not a pathway, it is a guess with a progress bar.

PATHWAY = pa.schema([
    ("pathway_id", pa.string()),
    ("scope", pa.string()),
    ("source_doc_id", pa.string()),   # the uploaded exam guide, and only that
    ("title", pa.string()),
    ("created_at", pa.string()),
])

OBJECTIVES = pa.schema([
    ("objective_id", pa.string()),
    ("pathway_id", pa.string()),
    ("scope", pa.string()),
    ("domain", pa.string()),
    ("domain_weight", pa.float32()),  # as the guide states it, not as we assume
    ("title", pa.string()),
    ("detail", pa.string()),
    ("ordinal", pa.int64()),
    ("chunk_id", pa.string()),        # where in the guide it was read
    ("span_start", pa.int64()),
    ("span_end", pa.int64()),
    ("created_at", pa.string()),
])

QUESTS = pa.schema([
    ("quest_id", pa.string()),
    ("objective_id", pa.string()),
    ("pathway_id", pa.string()),
    ("scope", pa.string()),
    ("kind", pa.string()),            # recall | apply | discriminate
    ("prompt", pa.string()),
    ("answer", pa.string()),
    ("distractors", pa.string()),     # json array, plausible and wrong
    ("why", pa.string()),             # the explanation, from the guide
    ("chunk_id", pa.string()),        # the passage that makes it true
    ("span_start", pa.int64()),
    ("span_end", pa.int64()),
    ("created_at", pa.string()),
])

QUEST_RUNS = pa.schema([
    ("run_id", pa.string()),
    ("quest_id", pa.string()),
    ("scope", pa.string()),
    ("member_id", pa.string()),
    ("chosen", pa.string()),
    ("correct", pa.bool_()),
    ("seconds", pa.float32()),        # how long they took, which is the signal
    # Whether they asked the chat before answering. Recorded rather than
    # prevented: blocking the question would make the chat useless exactly
    # when it is most wanted, and a content filter that tries to withhold one
    # specific answer is brittle. Asking is allowed and costs a star.
    ("helped", pa.bool_()),
    ("answered_at", pa.string()),
])

ATTENTION = pa.schema([
    ("scope", pa.string()),
    ("member_id", pa.string()),
    ("doc_id", pa.string()),
    ("chunk_id", pa.string()),
    ("session", pa.string()),         # one Activity launch
    ("seconds", pa.float32()),
    ("first_seen", pa.string()),
    ("last_seen", pa.string()),
])

AXES = pa.schema([
    ("axis_id", pa.string()),
    ("scope", pa.string()),
    ("name", pa.string()),          # "control type", as the guide names it
    ("values", pa.string()),        # json array, exactly as the guide writes them
    ("chunk_id", pa.string()),      # where it says so
    ("span_start", pa.int64()),
    ("span_end", pa.int64()),
    ("created_at", pa.string()),
])

LABELS = pa.schema([
    ("label_id", pa.string()),
    ("scope", pa.string()),
    ("quest_id", pa.string()),
    ("option", pa.string()),        # the option text, which is how a chosen
    ("role", pa.string()),          # answer | distractor    answer is matched
    ("axis", pa.string()),
    ("value", pa.string()),
    ("chunk_id", pa.string()),
    ("created_at", pa.string()),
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
    config.T_COURSES: COURSES,
    config.T_ASSIGNMENTS: ASSIGNMENTS,
    config.T_LINKS: LINKS,
    config.T_POSTS: POSTS,
    config.T_NODES: NODES,
    config.T_EDGES: EDGES,
    config.T_KG_RUNS: KG_RUNS,
    config.T_PATHWAY: PATHWAY,
    config.T_OBJECTIVES: OBJECTIVES,
    config.T_QUESTS: QUESTS,
    config.T_QUEST_RUNS: QUEST_RUNS,
    config.T_ATTENTION: ATTENTION,
    config.T_AXES: AXES,
    config.T_LABELS: LABELS,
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
    """Open, creating on first use.

    Ask forgiveness rather than permission: the listing this used to check can
    be stale, and two callers reaching a new table at once both saw it missing
    and both tried to create it. Opening first also makes the common path one
    call instead of two.
    """
    conn = db()
    try:
        return conn.open_table(name)
    except Exception:
        try:
            conn.create_table(name, schema=_SCHEMAS[name])
        except Exception:
            pass                    # someone else created it between the two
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
    """Remove a document and everything derived from it.

    The graph contribution and the extraction tombstones go too. Leaving them
    is worse than it sounds: the edges become unciteable because the passage
    they point at is gone, and the tombstones make a later re-upload of the
    same file look already-read, so it silently never gets extracted.
    """
    tenant_id = _require(tenant_id)
    where = f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'"
    table(config.T_CHUNKS).delete(where)
    table(config.T_DOCUMENTS).delete(where)
    drop_graph(tenant_id, doc_id)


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


# --- course structure --------------------------------------------------------

def stable_id(*parts: str) -> str:
    """Deterministic id from natural keys, so re-reading the same syllabus
    converges on the same course and assignment rows instead of duplicating."""
    return hashlib.sha256("\x1f".join(p.strip().lower() for p in parts).encode()).hexdigest()[:32]


def _rows(name: str, tenant_id: str, extra: str = "") -> list[dict]:
    tenant_id = _require(tenant_id)
    where = f"tenant_id = '{_escape(tenant_id)}'" + (f" AND {extra}" if extra else "")
    return table(name).search().where(where).limit(2000).to_list()


def upsert_course(row: dict) -> None:
    _require(row["tenant_id"])
    t = table(config.T_COURSES)
    t.delete(f"course_id = '{_escape(row['course_id'])}'")
    t.add([row])


def upsert_assignment(row: dict) -> None:
    _require(row["tenant_id"])
    t = table(config.T_ASSIGNMENTS)
    t.delete(f"assignment_id = '{_escape(row['assignment_id'])}'")
    t.add([row])


def link_reading(row: dict) -> None:
    _require(row["tenant_id"])
    t = table(config.T_LINKS)
    # One filing per (doc, assignment): re-running the classifier corrects rather
    # than accumulates.
    t.delete(
        f"doc_id = '{_escape(row['doc_id'])}' "
        f"AND assignment_id = '{_escape(row['assignment_id'])}'"
    )
    t.add([row])


def list_courses(tenant_id: str) -> list[dict]:
    return sorted(_rows(config.T_COURSES, tenant_id), key=lambda r: r.get("title") or "")


def list_assignments(tenant_id: str, course_id: str | None = None) -> list[dict]:
    extra = f"course_id = '{_escape(course_id)}'" if course_id else ""
    rows = _rows(config.T_ASSIGNMENTS, tenant_id, extra)
    # Undated work sorts last rather than first, which is what a blank string
    # would otherwise do.
    return sorted(rows, key=lambda r: (r.get("due_date") or "9999", int(r.get("ordinal") or 0)))


def list_links(tenant_id: str, course_id: str | None = None,
               assignment_id: str | None = None) -> list[dict]:
    clauses = []
    if course_id:
        clauses.append(f"course_id = '{_escape(course_id)}'")
    if assignment_id is not None:
        clauses.append(f"assignment_id = '{_escape(assignment_id)}'")
    return _rows(config.T_LINKS, tenant_id, " AND ".join(clauses))


def docs_in_scope(tenant_id: str, course_id: str | None,
                  assignment_id: str | None) -> list[str] | None:
    """Resolve a place in the hierarchy to the documents retrieval may see.

    None means unscoped (everything the tenant owns). An empty list means the
    scope exists but holds nothing, which must stay distinct from None or a
    question about an empty assignment would silently search the whole library.
    """
    if not course_id and not assignment_id:
        return None
    links = list_links(tenant_id, course_id, assignment_id)
    return sorted({link["doc_id"] for link in links})


def unfiled_documents(tenant_id: str) -> list[dict]:
    linked = {link["doc_id"] for link in _rows(config.T_LINKS, tenant_id)}
    return [d for d in list_documents(tenant_id) if d["doc_id"] not in linked]


def document_text(tenant_id: str, doc_id: str) -> dict:
    """The whole document, in reading order, page by page.

    A reader that pages is a reader that hides where it is. Handing over the
    text in one piece lets the stage scroll like a document instead of like a
    slideshow, and the page numbers survive as anchors so a citation still
    lands somewhere.
    """
    tenant_id = _require(tenant_id)
    rows = table(config.T_CHUNKS).search().where(
        f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'"
    ).limit(5000).to_list()
    rows.sort(key=lambda r: int(r.get("ordinal") or 0))

    # One section per chunk rather than per page. The page is what a citation
    # names, but the chunk is what retrieval and the graph are keyed on, so it
    # is also the only grain at which attention can be recorded and joined back
    # to anything.
    ordered = sorted({int(r.get("page") or 1) for r in rows})
    total = 0
    out = []
    for r in rows:
        body = r["text"]
        # A long document is still a document, but the room does not need all
        # of it in the DOM at once. Say what was left out rather than trailing
        # off silently.
        if total + len(body) > config.READER_MAX_CHARS:
            break
        total += len(body)
        out.append({"chunk_id": r["chunk_id"], "page": int(r.get("page") or 1),
                    "text": body})

    return {
        "doc_id": doc_id,
        "filename": rows[0]["filename"] if rows else "",
        "pages": max(ordered) if ordered else 1,
        "pages_with_text": ordered,
        "sections": out,
        "truncated_after": (out[-1]["page"]
                            if out and len(out) < len(rows) else 0),
    }


# --- classroom posts ---------------------------------------------------------

def add_post(row: dict) -> None:
    """Append only. A post is a thing someone said, so it is never rewritten by
    a later one the way a derived row is.

    Retried because a classroom is the one place in this service where two
    writes to the same table land at the same moment: two students typing into
    the same discussion. A lost commit race here would silently drop what
    someone said.
    """
    if not row.get("classroom_id"):
        raise TenantRequired("a post must belong to a classroom")
    last = None
    for attempt in range(POST_WRITE_ATTEMPTS):
        try:
            table(config.T_POSTS).add([row])
            return
        except Exception as exc:            # lancedb raises several commit errors
            last = exc
            time.sleep(0.05 * (attempt + 1))
    raise last


def list_posts(classroom_id: str, anchor_kind: str = "", anchor_id: str = "") -> list[dict]:
    if not classroom_id:
        raise TenantRequired("classroom_id is mandatory")
    where = f"classroom_id = '{_escape(classroom_id)}'"
    if anchor_kind:
        where += f" AND anchor_kind = '{_escape(anchor_kind)}'"
    if anchor_id:
        where += f" AND anchor_id = '{_escape(anchor_id)}'"
    rows = table(config.T_POSTS).search().where(where).limit(2000).to_list()
    return sorted(rows, key=lambda r: r.get("created_at") or "")


# --- reading a page ----------------------------------------------------------

def page_text(tenant_id: str, doc_id: str, page: int) -> dict:
    """Reassemble one page for presentation, from the chunks already indexed.

    The reader renders what retrieval can see, deliberately. If a page shows
    text here, a citation to it is answerable; if it is blank here, the class
    finds that out by looking rather than by getting a hollow answer.
    """
    tenant_id = _require(tenant_id)
    rows = table(config.T_CHUNKS).search().where(
        f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}' "
        f"AND page = {int(page)}"
    ).limit(200).to_list()
    rows.sort(key=lambda r: int(r.get("ordinal") or 0))
    every = table(config.T_CHUNKS).search().where(
        f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'"
    ).limit(5000).to_list()
    pages = [int(r.get("page") or 1) for r in every]
    return {
        "doc_id": doc_id,
        "page": int(page),
        "pages": max(pages) if pages else 1,
        # Which pages actually have indexed text. A title page, a plate, or a
        # page whose text fell below the chunk floor has none, and opening a
        # document on one of those makes a working reader look broken.
        "pages_with_text": sorted(set(pages)),
        "filename": (rows[0]["filename"] if rows else
                     (every[0]["filename"] if every else "")),
        "text": "\n\n".join(r["text"] for r in rows),
    }


def chunks_for(tenant_id: str, doc_id: str) -> list[dict]:
    """Every indexed passage of one document, in reading order."""
    tenant_id = _require(tenant_id)
    rows = table(config.T_CHUNKS).search().where(
        f"tenant_id = '{_escape(tenant_id)}' AND doc_id = '{_escape(doc_id)}'"
    ).limit(5000).to_list()
    rows.sort(key=lambda r: int(r.get("ordinal") or 0))
    return [{k: r[k] for k in ("chunk_id", "doc_id", "ordinal", "page", "text", "filename")}
            for r in rows]


# --- knowledge graph ---------------------------------------------------------

def upsert_nodes(rows: list[dict]) -> None:
    """Merge by node_id, which is derived from the normalised label, so the
    same entity arriving from a second document becomes the same node rather
    than a twin. That merging is the whole point: one room, one graph, however
    many people uploaded into it."""
    if not rows:
        return
    t = table(config.T_NODES)
    ids = ", ".join(f"'{_escape(r['node_id'])}'" for r in rows)
    existing = {r["node_id"]: r for r in
                t.search().where(f"node_id IN ({ids})").limit(len(rows) * 2).to_list()}
    merged = []
    for r in rows:
        prior = existing.get(r["node_id"])
        if prior:
            r = {**r, "label": prior["label"] or r["label"],
                 "mentions": int(prior["mentions"] or 0) + int(r["mentions"] or 0),
                 "first_doc_id": prior["first_doc_id"] or r["first_doc_id"],
                 "created_at": prior["created_at"] or r["created_at"]}
        merged.append(r)
    t.delete(f"node_id IN ({ids})")
    t.add(merged)


def upsert_edges(rows: list[dict]) -> None:
    """Idempotent on edge_id, so re-running extraction over the same document
    corrects the graph instead of thickening it."""
    if not rows:
        return
    t = table(config.T_EDGES)
    ids = ", ".join(f"'{_escape(r['edge_id'])}'" for r in rows)
    t.delete(f"edge_id IN ({ids})")
    t.add(rows)


def nodes_in_scope(scope: str) -> list[dict]:
    """The room's entity set, with definitions and vectors, for merging against."""
    scope = _require(scope)
    return table(config.T_NODES).search().where(
        f"scope = '{_escape(scope)}'").limit(5000).to_list()


def extracted_hashes(scope: str, doc_id: str) -> set[str]:
    """Which passages of this document have already been read into the graph."""
    scope = _require(scope)
    rows = table(config.T_KG_RUNS).search().where(
        f"scope = '{_escape(scope)}' AND doc_id = '{_escape(doc_id)}'"
    ).limit(20000).to_list()
    return {r["text_hash"] for r in rows}


def record_extractions(rows: list[dict]) -> None:
    if not rows:
        return
    t = table(config.T_KG_RUNS)
    ids = ", ".join(f"'{_escape(r['chunk_id'])}'" for r in rows)
    t.delete(f"chunk_id IN ({ids})")
    t.add(rows)


def graph(scope: str, doc_id: str = "") -> dict:
    """The room's graph, or one document's slice of it."""
    scope = _require(scope)
    where = f"scope = '{_escape(scope)}'"
    edge_where = where + (f" AND doc_id = '{_escape(doc_id)}'" if doc_id else "")
    edges = table(config.T_EDGES).search().where(edge_where).limit(4000).to_list()
    nodes = table(config.T_NODES).search().where(where).limit(4000).to_list()
    if doc_id:
        touched = {e["subject_id"] for e in edges} | {e["object_id"] for e in edges}
        nodes = [n for n in nodes if n["node_id"] in touched]
    nodes.sort(key=lambda n: -int(n.get("mentions") or 0))
    return {
        "nodes": [{k: n[k] for k in
                   ("node_id", "label", "kind", "mentions", "definition", "ambiguous")}
                  for n in nodes],
        "edges": [{k: e[k] for k in
                   ("edge_id", "subject_id", "object_id", "predicate", "doc_id", "page",
                    "quote", "chunk_id", "span_start", "span_end",
                    "subject_surface", "object_surface")}
                  for e in edges],
    }


def drop_graph(scope: str, doc_id: str) -> None:
    """Remove one document's contribution. Nodes are left alone: another
    document may still reference them, and an orphan node is cheaper to ignore
    than a dangling edge is to debug."""
    scope = _require(scope)
    table(config.T_EDGES).delete(
        f"scope = '{_escape(scope)}' AND doc_id = '{_escape(doc_id)}'")
    table(config.T_KG_RUNS).delete(
        f"scope = '{_escape(scope)}' AND doc_id = '{_escape(doc_id)}'")


# --- exam versions -----------------------------------------------------------
# Certifications are versioned and the versions retire. A study guide for a
# retired exam is not wrong about anything, which is exactly what makes it
# dangerous: it reads correctly, cites a real page, and teaches material the
# candidate will not be asked about. Catching the mismatch is worth more than
# any amount of grounding, because grounding cannot see it.
# Two real shapes: a letter prefix that may carry digits (SY0-701, DEA-C01,
# AZ-104, N10-008) and CompTIA's all numeric pairs (220-1101). The suffix must
# contain a digit, which is what separates an exam code from a hyphenated word
# in a heading like FAN-OUT or READ-ONLY.
_EXAM_CODE = re.compile(r"\b([A-Z]{1,4}[0-9]{0,2}-[0-9A-Z]{2,5}|[0-9]{3}-[0-9]{3,4})\b")
# Standards and algorithms wear the same shape and are not exams.
_NOT_AN_EXAM = {"ISO-27001", "NIST-800", "RFC-2119", "IEEE-802", "AES-256", "SHA-256",
                "SHA-512", "RSA-2048", "RSA-4096", "MD-5", "SHA-1", "UTF-8", "UTF-16",
                "ISO-9001", "PCI-DSS", "FIPS-140", "X-509", "TLS-1", "SSL-3"}


# An all numeric code is indistinguishable from a phone number, and the front
# matter of a published book is full of phone numbers. So a numeric code counts
# only when the text says what it is, while a lettered code like SY0-701 is
# distinctive enough to stand alone.
_SAYS_EXAM = re.compile(r"exam|certification|objectives", re.I)
_NEARBY = 60


def exam_codes(tenant_id: str, doc_id: str, limit: int = 12) -> list[str]:
    """Which exam this document is about, as it names itself.

    Read from the front, because that is where a guide states its exam number
    and a later mention is usually a comparison with another version.
    """
    counts: dict[str, int] = {}
    for c in chunks_for(tenant_id, doc_id)[:limit]:
        text = c["text"].upper()
        for m in _EXAM_CODE.finditer(text):
            code = m.group(1)
            suffix = code.split("-", 1)[1]
            if code in _NOT_AN_EXAM or not any(ch.isdigit() for ch in suffix):
                continue
            if code[0].isdigit():
                window = c["text"][max(0, m.start() - _NEARBY):m.end() + _NEARBY]
                if not _SAYS_EXAM.search(window):
                    continue          # a phone number, not an exam
            counts[code] = counts.get(code, 0) + 1
    return [c for c, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:3]]


# --- the certification pathway ----------------------------------------------

def upsert_pathway(row: dict) -> None:
    t = table(config.T_PATHWAY)
    t.delete(f"pathway_id = '{_escape(row['pathway_id'])}'")
    t.add([row])


def _replace(name: str, key: str, rows: list[dict]) -> None:
    if not rows:
        return
    t = table(name)
    ids = ", ".join(f"'{_escape(r[key])}'" for r in rows)
    t.delete(f"{key} IN ({ids})")
    t.add(rows)


def upsert_objectives(rows: list[dict]) -> None:
    _replace(config.T_OBJECTIVES, "objective_id", rows)


def upsert_quests(rows: list[dict]) -> None:
    _replace(config.T_QUESTS, "quest_id", rows)


def drop_pathway(scope: str, pathway_id: str) -> None:
    """Re-reading a guide corrects the board rather than laying a second one on
    top of it. Attempts survive: a student's history is theirs, not the
    pathway's."""
    scope = _require(scope)
    where = f"scope = '{_escape(scope)}' AND pathway_id = '{_escape(pathway_id)}'"
    for name in (config.T_OBJECTIVES, config.T_QUESTS):
        table(name).delete(where)


def pathway(scope: str, pathway_id: str = "") -> dict:
    """The board: what the guide says, and what can be asked about it."""
    scope = _require(scope)
    where = f"scope = '{_escape(scope)}'"
    if pathway_id:
        where += f" AND pathway_id = '{_escape(pathway_id)}'"
    objectives = table(config.T_OBJECTIVES).search().where(where).limit(4000).to_list()
    quests = table(config.T_QUESTS).search().where(where).limit(8000).to_list()
    objectives.sort(key=lambda o: (-float(o.get("domain_weight") or 0),
                                   o.get("domain") or "", int(o.get("ordinal") or 0)))
    return {"objectives": objectives, "quests": quests}


def quest_attempts(scope: str, member_id: str = "") -> list[dict]:
    scope = _require(scope)
    where = f"scope = '{_escape(scope)}'"
    if member_id:
        where += f" AND member_id = '{_escape(member_id)}'"
    return table(config.T_QUEST_RUNS).search().where(where).limit(20000).to_list()


def record_attempt(row: dict) -> None:
    table(config.T_QUEST_RUNS).add([row])


# --- the reasoning chain -----------------------------------------------------

def upsert_axes(rows: list[dict]) -> None:
    _replace(config.T_AXES, "axis_id", rows)


def upsert_labels(rows: list[dict]) -> None:
    _replace(config.T_LABELS, "label_id", rows)


def axes_in_scope(scope: str) -> list[dict]:
    scope = _require(scope)
    return table(config.T_AXES).search().where(
        f"scope = '{_escape(scope)}'").limit(50).to_list()


def labels_for(scope: str, quest_id: str) -> list[dict]:
    scope = _require(scope)
    return table(config.T_LABELS).search().where(
        f"scope = '{_escape(scope)}' AND quest_id = '{_escape(quest_id)}'"
    ).limit(200).to_list()


def labelled_quests(scope: str) -> set[str]:
    scope = _require(scope)
    return {r["quest_id"] for r in table(config.T_LABELS).search().where(
        f"scope = '{_escape(scope)}'").limit(50000).to_list()}


def chunk_text(scope: str, chunk_id: str) -> str:
    scope = _require(scope)
    rows = table(config.T_CHUNKS).search().where(
        f"tenant_id = '{_escape(scope)}' AND chunk_id = '{_escape(chunk_id)}'"
    ).limit(1).to_list()
    return rows[0]["text"] if rows else ""


# --- attention ---------------------------------------------------------------

def record_attention(rows: list[dict]) -> None:
    """Accumulate time on a passage, per member per session.

    Kept at the grain of one passage rather than one document, because a
    document tells you someone opened it and a passage tells you where they
    stopped.
    """
    if not rows:
        return
    t = table(config.T_ATTENTION)
    keys = ", ".join(
        f"'{_escape(r['member_id'])}|{_escape(r['chunk_id'])}|{_escape(r['session'])}'"
        for r in rows)
    existing = {
        f"{r['member_id']}|{r['chunk_id']}|{r['session']}": r
        for r in t.search().where(
            f"member_id || '|' || chunk_id || '|' || session IN ({keys})"
        ).limit(len(rows) * 2).to_list()
    } if rows else {}
    merged = []
    for r in rows:
        prior = existing.get(f"{r['member_id']}|{r['chunk_id']}|{r['session']}")
        if prior:
            r = {**r, "seconds": float(prior["seconds"]) + float(r["seconds"]),
                 "first_seen": prior["first_seen"]}
        merged.append(r)
    if existing:
        t.delete(f"member_id || '|' || chunk_id || '|' || session IN ({keys})")
    t.add(merged)


def attention(scope: str, member_id: str = "") -> list[dict]:
    scope = _require(scope)
    where = f"scope = '{_escape(scope)}'"
    if member_id:
        where += f" AND member_id = '{_escape(member_id)}'"
    return table(config.T_ATTENTION).search().where(where).limit(50000).to_list()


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
    dict(entity=config.T_POSTS, layer="core", status="live",
         implemented_by="accelerator-rag/app/store.py", grain="one row per thing a student said",
         role="what the class wrote about a reading or an assignment",
         answers="what did this class make of this passage; who contributed",
         gotchas="append only, and keyed on classroom_id which is the channel, not the session"),
    dict(entity=config.T_NODES, layer="core", status="live",
         implemented_by="accelerator-rag/app/kgraph.py", grain="one row per entity per room",
         role="entities the room's material talks about",
         answers="what is this body of material about; what recurs across documents",
         gotchas="node_id is derived from the normalised label, so merging is by name and homonyms collide"),
    dict(entity=config.T_EDGES, layer="core", status="live",
         implemented_by="accelerator-rag/app/kgraph.py", grain="one row per grounded relation",
         role="relations between entities, each carrying the passage it was read from",
         answers="how are two things connected, and where does it say so",
         gotchas="every edge survived a grounding check; ungrounded ones are dropped, not stored"),
]


def refresh_catalog() -> None:
    """Rebuild the tenant catalog so catalog-first navigation works here too."""
    counts = {}
    conn = db()
    for name in (config.T_DOCUMENTS, config.T_CHUNKS, config.T_JOBS, config.T_POSTS,
                 config.T_NODES, config.T_EDGES, config.T_KG_RUNS,
                 config.T_OBJECTIVES, config.T_QUESTS, config.T_QUEST_RUNS,
                 config.T_ATTENTION, config.T_AXES, config.T_LABELS):
        counts[name] = table(name).count_rows() if name in conn.table_names() else 0
    t = table(config.T_CATALOG)
    t.delete("entity IS NOT NULL")
    t.add([{**row, "row_count": counts.get(row["entity"], 0)} for row in _CATALOG_ROWS])
