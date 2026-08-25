"""The ingest pipeline, as a LangGraph.

    receive ─▶ extract ─▶ assess ─┬─▶ chunk ─▶ embed ─▶ index ─▶ verify ─┬─▶ commit
       │                    ▲     │              ▲                        │
       │                    │     ├─(no text)─▶ ocr                       │
       └─(already ingested)─┘     └─(unreadable)─────────▶ fail           │
                                                 └────── refine ◀─────────┘

`verify` is what makes this a graph rather than a script. After indexing, it
asks the local model to write probe questions from passages it can actually see,
puts each one back through retrieval, and measures whether the passage it came
from comes back. A document that indexed but cannot be retrieved is a silent
failure otherwise: uploads look fine and answers are hollow. When the score is
short, `refine` tightens the chunking and the document goes round again, within
a fixed attempt budget.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import chunk as chunking
from . import config, extract, llm, ocr, store
from .embed import EmbedderDown, get_embedder


class IngestState(TypedDict, total=False):
    job_id: str
    tenant_id: str
    doc_id: str
    filename: str
    mime: str
    data: bytes

    pages: list[Any]
    chunks: list[Any]
    # Declared, not ad-hoc: LangGraph merges only keys present in the state
    # schema, so an undeclared scratch key silently vanishes between nodes.
    vectors: list[Any]
    chunk_chars: int
    chunk_overlap: int
    attempt: int
    ocr_attempted: bool

    pages_count: int
    chunk_count: int
    verify_score: float
    status: str          # ready | failed | duplicate
    detail: str


def _mark(state: IngestState, node: str, status: str = "running", detail: str = "") -> None:
    store.record_job(
        state["job_id"], state.get("doc_id", ""), state["tenant_id"],
        node, int(state.get("attempt", 0)), status, detail,
    )


# --- nodes -------------------------------------------------------------------

def receive(state: IngestState) -> IngestState:
    """Content-address the upload. Same bytes from the same tenant is the same
    document, which is what makes the whole pipeline idempotent."""
    doc_id = store.content_id(state["data"])
    state["doc_id"] = doc_id
    state.setdefault("attempt", 0)
    state.setdefault("chunk_chars", config.CHUNK_CHARS)
    state.setdefault("chunk_overlap", config.CHUNK_OVERLAP)
    _mark(state, "receive")

    existing = store.get_document(state["tenant_id"], doc_id)
    if existing and existing.get("status") == "ready":
        state["status"] = "duplicate"
        state["chunk_count"] = int(existing.get("chunk_count") or 0)
        state["verify_score"] = float(existing.get("verify_score") or 0.0)
        state["detail"] = "already ingested"
        return state

    store.upsert_document({
        "doc_id": doc_id, "tenant_id": state["tenant_id"],
        "filename": state["filename"], "mime": state["mime"],
        "bytes_len": len(state["data"]), "pages": 0, "chunk_count": 0,
        "status": "pending", "detail": "", "verify_score": 0.0,
        "chunk_chars": state["chunk_chars"], "chunk_overlap": state["chunk_overlap"],
        "created_at": store.now(), "updated_at": store.now(),
    })
    return state


def extract_node(state: IngestState) -> IngestState:
    """Read the file, and treat a file that cannot be read as a failed document
    rather than as a failed pipeline.

    An encrypted PDF, a truncated upload, a format that lies about itself: all
    of those used to raise out of here and take the whole ingest with them, so
    one bad file in a room meant a traceback instead of a labelled tile. The
    promise is that anything can be dropped in, and that promise includes the
    things that turn out to be unreadable.
    """
    _mark(state, "extract")
    try:
        pages = extract.extract(state["mime"], state["data"])
    except Exception as exc:
        state["pages"], state["pages_count"] = [], 0
        state["status"] = "failed"
        state["detail"] = f"could not be read: {type(exc).__name__}: {exc}"[:300]
        return state
    state["pages"] = pages
    state["pages_count"] = len(pages)
    return state


def assess(state: IngestState) -> IngestState:
    """Quality gate. A scanned PDF yields pages of near-nothing; indexing it
    produces a corpus that answers every question with silence."""
    _mark(state, "assess")
    pages = state["pages"]
    total = sum(len(p.text) for p in pages)
    per_page = total / max(len(pages), 1)
    if total == 0:
        state["status"] = "failed"
        state["detail"] = "no text layer found"
    elif per_page < config.MIN_CHARS_PER_PAGE and len(pages) > 1:
        state["status"] = "failed"
        state["detail"] = (
            f"only {per_page:.0f} characters per page; this looks like a scan "
            "rather than a text document"
        )
    return state


def ocr_node(state: IngestState) -> IngestState:
    """Recover text from pixels, once, before giving up on a document.

    This runs only after `assess` has found no usable text layer, which is what
    keeps it off the fast path: a PDF that was born digital never pays for it.
    Clearing `status` hands the verdict back to `assess`, so recognised text
    passes exactly the same quality bar as extracted text rather than a softer
    one.
    """
    _mark(state, "ocr")
    state["ocr_attempted"] = True
    try:
        pages = ocr.run(state["mime"], state["data"])
    except Exception as exc:
        state["detail"] = f"no text layer, and recognition failed: {exc}"
        return state

    recovered = sum(len(p.text) for p in pages)
    if recovered < config.MIN_CHARS_PER_PAGE:
        state["detail"] = (
            "no text layer, and recognition found nothing readable "
            f"({recovered} characters across {len(pages)} page(s))"
        )
        return state

    state["pages"] = pages
    state["pages_count"] = len(pages)
    state["status"] = ""
    state["detail"] = f"text recovered by OCR from {len(pages)} page(s)"
    return state


def chunk_node(state: IngestState) -> IngestState:
    _mark(state, "chunk")
    chunks = chunking.split_pages(
        state["pages"], state["chunk_chars"], state["chunk_overlap"], config.MIN_CHUNK_CHARS,
    )
    state["chunks"] = chunks
    state["chunk_count"] = len(chunks)
    if not chunks:
        state["status"] = "failed"
        state["detail"] = "extraction produced no chunk large enough to index"
    return state


async def embed_node(state: IngestState) -> IngestState:
    _mark(state, "embed")
    try:
        vectors = await get_embedder().embed([c.text for c in state["chunks"]])
    except EmbedderDown as exc:
        state["status"] = "failed"
        state["detail"] = f"embedder unavailable: {exc}"
        return state
    state["vectors"] = vectors
    return state


def index(state: IngestState) -> IngestState:
    _mark(state, "index")
    doc_id, tenant_id = state["doc_id"], state["tenant_id"]
    rows = [{
        "chunk_id": c.id_for(doc_id), "doc_id": doc_id, "tenant_id": tenant_id,
        "filename": state["filename"], "ordinal": c.ordinal, "page": c.page,
        "text": c.text, "vector": v, "created_at": store.now(),
    } for c, v in zip(state["chunks"], state["vectors"])]
    store.replace_chunks(tenant_id, doc_id, rows)
    return state


async def _probe_questions(passages: list[str]) -> list[str]:
    prompt = (
        "For each numbered passage below, write one specific question that the "
        "passage answers. Use wording a reader would use, not the passage's own "
        "phrasing. Reply with a JSON array of strings, nothing else.\n\n"
        + "\n\n".join(f"{i + 1}. {p[:900]}" for i, p in enumerate(passages))
    )
    text = await llm.complete(prompt, max_tokens=config.VERIFY_MAX_TOKENS,
                              temperature=0.2)
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end == -1:
        raise RuntimeError("model did not return a JSON array")
    return [str(q) for q in json.loads(text[start:end + 1])][:len(passages)]


async def verify(state: IngestState) -> IngestState:
    """Retrieval round-trip: can a question written from a passage find it?"""
    _mark(state, "verify")
    chunks = state["chunks"]
    step = max(1, len(chunks) // config.VERIFY_PROBES)
    sampled = chunks[::step][:config.VERIFY_PROBES]

    try:
        questions = await _probe_questions([c.text for c in sampled])
        vectors = await get_embedder().embed(questions, is_query=True)
    except Exception as exc:
        # Verification is a quality gate, not a correctness gate. If the model or
        # embedder is unavailable we index anyway and say the score is unknown,
        # rather than throwing away a document that is probably fine.
        state["verify_score"] = -1.0
        state["detail"] = f"indexed, but verification could not run: {exc}"
        return state

    hits = 0
    for target, vector in zip(sampled, vectors):
        results = store.search_chunks(
            state["tenant_id"], vector, config.RETRIEVE_K, [state["doc_id"]],
        )
        if any(r["ordinal"] == target.ordinal for r in results):
            hits += 1
    state["verify_score"] = hits / max(len(sampled), 1)
    return state


def refine(state: IngestState) -> IngestState:
    """Smaller windows with more overlap: the usual cause of a passage failing to
    come back is that it was diluted inside a chunk covering several topics."""
    state["attempt"] = int(state.get("attempt", 0)) + 1
    state["chunk_chars"] = max(config.MIN_CHUNK_CHARS, int(state["chunk_chars"] * 0.6))
    state["chunk_overlap"] = min(int(state["chunk_overlap"] * 1.5), state["chunk_chars"] // 2)
    _mark(state, "refine", detail=f"retry at chunk_chars={state['chunk_chars']}")
    return state


def commit(state: IngestState) -> IngestState:
    state["status"] = "ready"
    store.upsert_document({
        "doc_id": state["doc_id"], "tenant_id": state["tenant_id"],
        "filename": state["filename"], "mime": state["mime"],
        "bytes_len": len(state["data"]), "pages": int(state.get("pages_count") or 0),
        "chunk_count": int(state.get("chunk_count") or 0), "status": "ready",
        "detail": state.get("detail", ""),
        "verify_score": float(state.get("verify_score") or 0.0),
        "chunk_chars": state["chunk_chars"], "chunk_overlap": state["chunk_overlap"],
        "created_at": store.now(), "updated_at": store.now(),
    })
    store.refresh_catalog()
    _mark(state, "commit", status="done", detail=state.get("detail", ""))
    return state


def fail(state: IngestState) -> IngestState:
    doc = store.get_document(state["tenant_id"], state.get("doc_id", "")) or {}
    store.upsert_document({
        **{k: doc.get(k) for k in ("doc_id", "tenant_id", "filename", "mime",
                                   "bytes_len", "created_at")},
        "doc_id": state["doc_id"], "tenant_id": state["tenant_id"],
        "filename": state["filename"], "mime": state["mime"],
        "bytes_len": len(state["data"]),
        "pages": int(state.get("pages_count") or 0), "chunk_count": 0,
        "status": "failed", "detail": state.get("detail", "ingest failed"),
        "verify_score": 0.0, "chunk_chars": state["chunk_chars"],
        "chunk_overlap": state["chunk_overlap"],
        "created_at": doc.get("created_at") or store.now(), "updated_at": store.now(),
    })
    _mark(state, "fail", status="failed", detail=state.get("detail", ""))
    return state


# --- edges -------------------------------------------------------------------

def after_receive(state: IngestState) -> str:
    return "done" if state.get("status") == "duplicate" else "continue"


def after_assess(state: IngestState) -> str:
    """A document with no text layer is not necessarily a lost cause: it may be
    a photograph. Recognition is attempted at most once, so the pair of nodes
    cannot ping-pong."""
    if state.get("status") != "failed":
        return "chunk"
    if not state.get("ocr_attempted") and ocr.available(state["mime"]):
        return "ocr"
    return "fail"


def after_chunk(state: IngestState) -> str:
    return "fail" if state.get("status") == "failed" else "embed"


def after_embed(state: IngestState) -> str:
    return "fail" if state.get("status") == "failed" else "index"


def after_verify(state: IngestState) -> str:
    score = float(state.get("verify_score", 0.0))
    if score < 0:                       # verification unavailable, not a failure
        return "commit"
    if score >= config.VERIFY_THRESHOLD:
        return "commit"
    if int(state.get("attempt", 0)) >= config.MAX_REFINE_ATTEMPTS:
        state["detail"] = (
            f"indexed with a weak retrieval score ({score:.0%}) after "
            f"{state['attempt']} refinement attempts"
        )
        return "commit"
    return "refine"


def build():
    g = StateGraph(IngestState)
    g.add_node("receive", receive)
    g.add_node("extract", extract_node)
    g.add_node("assess", assess)
    g.add_node("ocr", ocr_node)
    g.add_node("chunk", chunk_node)
    g.add_node("embed", embed_node)
    g.add_node("index", index)
    g.add_node("verify", verify)
    g.add_node("refine", refine)
    g.add_node("commit", commit)
    g.add_node("fail", fail)

    g.add_edge(START, "receive")
    g.add_conditional_edges("receive", after_receive, {"continue": "extract", "done": END})
    # A file that could not be read at all still goes through assess, which is
    # where the ocr detour is decided: a photograph also arrives with no text.
    g.add_edge("extract", "assess")
    g.add_conditional_edges("assess", after_assess,
                            {"chunk": "chunk", "ocr": "ocr", "fail": "fail"})
    g.add_edge("ocr", "assess")
    g.add_conditional_edges("chunk", after_chunk, {"embed": "embed", "fail": "fail"})
    g.add_conditional_edges("embed", after_embed, {"index": "index", "fail": "fail"})
    g.add_edge("index", "verify")
    g.add_conditional_edges("verify", after_verify, {"commit": "commit", "refine": "refine"})
    g.add_edge("refine", "chunk")
    g.add_edge("commit", END)
    g.add_edge("fail", END)
    return g.compile()


INGEST = build()


async def ingest(tenant_id: str, filename: str, mime: str, data: bytes) -> dict:
    job_id = uuid.uuid4().hex
    state: IngestState = {
        "job_id": job_id, "tenant_id": tenant_id,
        "filename": filename, "mime": mime, "data": data,
    }
    final = await INGEST.ainvoke(state, {"recursion_limit": 50})
    return {
        "job_id": job_id,
        "doc_id": final.get("doc_id"),
        "filename": filename,
        "status": final.get("status", "ready"),
        "pages": final.get("pages_count", 0),
        "chunks": final.get("chunk_count", 0),
        "verify_score": final.get("verify_score", 0.0),
        "attempts": final.get("attempt", 0),
        "detail": final.get("detail", ""),
    }
