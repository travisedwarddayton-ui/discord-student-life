"""HTTP surface. Serves the room and the API from one origin, which keeps
Discord's URL mapping to a single root entry.

Tenancy is established here and nowhere else: the client sends the Discord
access token it obtained in the iframe, this service asks Discord who that is,
and the resulting user id becomes the tenant. The client never names its own
tenant, so a crafted request cannot read another student's material.
"""
from __future__ import annotations

import asyncio
import hashlib
import pathlib

import httpx
from fastapi import (Depends, FastAPI, File, Form, Header, HTTPException,
                     Response, UploadFile)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import (answer, classroom, config, diagnose, extract, graph, identity,
               kgraph, pathway, realtime, store, taxonomy)

STATIC = pathlib.Path(__file__).parent / "static"

app = FastAPI(title="accelerator-rag", version="0.1.0")


@app.middleware("http")
async def trace(request, call_next):
    """Record who is actually calling. Client IP alone cannot distinguish
    Discord's proxy from a browser on the same machine, and that distinction is
    the whole diagnosis when an Activity renders blank."""
    h = request.headers
    print(
        f"[trace] {request.method} {request.url.path}"
        f" ua={h.get('user-agent', '-')[:60]!r}"
        f" origin={h.get('origin', '-')}"
        f" referer={h.get('referer', '-')[:80]}"
        f" xff={h.get('x-forwarded-for', '-')}"
        f" host={h.get('host', '-')}",
        flush=True,
    )
    return await call_next(request)


@app.middleware("http")
async def allow_discord_frame(request, call_next):
    response = await call_next(request)
    # Activities are iframed by the Discord client; an X-Frame-Options of DENY or
    # SAMEORIGIN anywhere in the chain blanks the page with no console error.
    if "x-frame-options" in response.headers:
        del response.headers["x-frame-options"]
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors https://*.discord.com https://discord.com "
        "https://*.discordsays.com"
    )
    return response


async def member(authorization: str = Header(default="")):
    """Resolve the caller against Discord. Fails closed."""
    try:
        return await identity.resolve(authorization)
    except identity.NotAuthenticated as exc:
        raise HTTPException(401, str(exc)) from exc


async def tenant(authorization: str = Header(default="")) -> str:
    """The caller's personal scope, for everything outside a classroom."""
    return identity.tenant_id((await member(authorization)).id)


def scope_of(classroom_id: str, personal: str) -> str:
    """Material belongs either to one student or to one class.

    A classroom is a channel, so the same class next week is the same scope and
    last week's readings are still there. Membership is not checked here: a
    student who can reach the Activity is already in the channel Discord put
    them in, and re-deriving that would be a second, weaker, answer to a
    question Discord has already answered.
    """
    cid = (classroom_id or "").strip()
    return f"{config.CLASSROOM_PREFIX}:{cid}" if cid else personal


@app.get("/acc/health")
async def health():
    conn = store.db()
    return {
        "ok": True, "tenant_db": str(config.LANCE_DIR),
        "tables": sorted(conn.table_names()),
        "embed": f"{config.EMBED_MODEL}@{config.EMBED_DIM}",
        "llm": config.LLM_MODEL,
        "supported_uploads": extract.supported(),
    }


@app.get("/acc/api/config")
async def client_config():
    return {
        "client_id": config.DISCORD_CLIENT_ID,
        "redirect_uri": config.DISCORD_REDIRECT_URI,
    }


@app.post("/acc/api/token")
async def token(payload: dict):
    """Exchange the Activity's authorize code for an access token. The client
    secret stays server-side.

    No redirect_uri is sent, matching the authorize call: the RPC flow never
    supplied one, so echoing a value here would fail the consistency check.
    """
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post("https://discord.com/api/oauth2/token", data={
            "client_id": config.DISCORD_CLIENT_ID,
            "client_secret": config.DISCORD_CLIENT_SECRET,
            "grant_type": "authorization_code",
            "code": payload.get("code", ""),
        })
    if r.status_code != 200:
        return JSONResponse(r.json(), status_code=r.status_code)
    return {"access_token": r.json()["access_token"]}


@app.post("/acc/api/upload")
async def upload(file: UploadFile = File(...), classroom_id: str = Form(default=""),
                 tenant_id: str = Depends(tenant)):
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"file exceeds {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
    try:
        mime = extract.resolve(file.content_type, file.filename or "")
    except extract.UnsupportedType as exc:
        raise HTTPException(415, str(exc))
    scope = scope_of(classroom_id, tenant_id)
    result = await graph.ingest(scope, file.filename or "untitled", mime, data)

    # Tell the room, then start reading. Both are fire and forget on purpose:
    # whoever uploaded should get their response back the moment the document
    # is searchable, not when the graph is finished.
    room = classroom.Classroom.find(classroom_id) if classroom_id else None
    if room is not None:
        room.note_upload({
            "doc_id": result.get("doc_id"), "filename": result.get("filename"),
            "status": result.get("status"), "pages": result.get("pages"),
            "chunks": result.get("chunks"), "detail": result.get("detail"),
        })
    if result.get("status") == "ready":
        asyncio.create_task(_read_into_graph(scope, result, room))
    return result


async def _read_into_graph(scope: str, doc: dict, room) -> None:
    """Background: turn a document into part of the room's graph."""
    def progress(p):
        if room is not None:
            room.note_graph(p)
    try:
        await kgraph.build_for(scope, doc["doc_id"], doc.get("filename", ""), progress)
    except Exception as exc:
        print(f"[kgraph] {doc.get('filename')!r} failed: {exc!r}", flush=True)
        progress({"state": "failed", "doc_id": doc["doc_id"], "detail": str(exc)[:300]})


@app.get("/acc/api/documents")
async def documents(classroom_id: str = "", tenant_id: str = Depends(tenant)):
    return {"documents": [{
        "doc_id": d["doc_id"], "filename": d["filename"], "status": d["status"],
        "pages": d["pages"], "chunks": d["chunk_count"],
        "verify_score": d["verify_score"], "detail": d["detail"],
    } for d in store.list_documents(scope_of(classroom_id, tenant_id))]}


@app.delete("/acc/api/documents/{doc_id}")
async def remove(doc_id: str, tenant_id: str = Depends(tenant)):
    store.delete_document(tenant_id, doc_id)
    store.refresh_catalog()
    return {"deleted": doc_id}


@app.post("/acc/api/ask")
async def ask(payload: dict, tenant_id: str = Depends(tenant)):
    question = (payload.get("question") or "").strip()
    if not question:
        raise HTTPException(400, "question is required")
    scope = scope_of(payload.get("classroom_id") or "", tenant_id)
    return await answer.ask(scope, question, payload.get("doc_ids"))


@app.get("/acc/api/page")
async def page(doc_id: str, page: int = 1, classroom_id: str = "",
               tenant_id: str = Depends(tenant)):
    """One page of material, for the stage. Serves what retrieval can see."""
    return store.page_text(scope_of(classroom_id, tenant_id), doc_id, max(1, page))


@app.get("/acc/api/graph")
async def knowledge_graph(classroom_id: str = "", doc_id: str = "",
                          tenant_id: str = Depends(tenant)):
    """The room's graph, or one document's slice of it."""
    return store.graph(scope_of(classroom_id, tenant_id), doc_id)


@app.get("/acc/api/document")
async def document(doc_id: str, classroom_id: str = "", tenant_id: str = Depends(tenant)):
    """A whole document for the stage to scroll through."""
    return store.document_text(scope_of(classroom_id, tenant_id), doc_id)


@app.get("/acc/api/board")
async def board(classroom_id: str = "", tenant_id: str = Depends(tenant),
                member=Depends(member)):
    """The pathway, with this member's progress and the room's attention on it.

    Coverage is reported per domain against the weighting the guide itself
    states, because the whole point of building on a certification is that the
    target comes from outside rather than from us.
    """
    scope = scope_of(classroom_id, tenant_id)
    board = store.pathway(scope)
    attempts = store.quest_attempts(scope)
    seen = store.attention(scope)

    mine = {a["quest_id"] for a in attempts if a["member_id"] == member.id and a["correct"]}
    tried = {a["quest_id"] for a in attempts if a["member_id"] == member.id}
    seconds_by_chunk: dict[str, float] = {}
    for row in seen:
        seconds_by_chunk[row["chunk_id"]] = (
            seconds_by_chunk.get(row["chunk_id"], 0.0) + float(row["seconds"]))

    quests_by_objective: dict[str, list] = {}
    for q in board["quests"]:
        quests_by_objective.setdefault(q["objective_id"], []).append(q)

    domains: dict[str, dict] = {}
    for o in board["objectives"]:
        d = domains.setdefault(o["domain"], {
            "domain": o["domain"], "weight": float(o["domain_weight"] or 0),
            "objectives": 0, "quests": 0, "cleared": 0, "attempted": 0, "seconds": 0.0,
        })
        d["objectives"] += 1
        d["seconds"] += seconds_by_chunk.get(o["chunk_id"], 0.0)
        for q in quests_by_objective.get(o["objective_id"], []):
            d["quests"] += 1
            d["cleared"] += 1 if q["quest_id"] in mine else 0
            d["attempted"] += 1 if q["quest_id"] in tried else 0

    total_seconds = sum(d["seconds"] for d in domains.values()) or 1.0
    for d in domains.values():
        d["attention_share"] = round(100 * d["seconds"] / total_seconds, 1)
        d["progress"] = round(100 * d["cleared"] / d["quests"], 1) if d["quests"] else 0.0

    # Which exam each document on the shelf is about. A board built from one
    # exam version and studied from another reads correctly and teaches
    # retired material, and no amount of grounding can see that.
    guide_doc = ""
    rows = store.table(config.T_PATHWAY).search().where(
        f"scope = '{scope}'").limit(10).to_list()
    if rows:
        guide_doc = rows[0]["source_doc_id"]
    versions, guide_version = [], []
    for d in store.list_documents(scope):
        codes = store.exam_codes(scope, d["doc_id"])
        if not codes:
            continue
        versions.append({"filename": d["filename"], "codes": codes})
        if d["doc_id"] == guide_doc:
            guide_version = codes
    mismatched = [v["filename"] for v in versions
                  if guide_version and not set(v["codes"]) & set(guide_version)]

    return {
        "exam": guide_version, "material_versions": versions,
        "version_mismatch": mismatched,
        "domains": sorted(domains.values(), key=lambda d: -d["weight"]),
        "objectives": len(board["objectives"]), "quests": len(board["quests"]),
        "cleared": len(mine), "attempted": len(tried),
        # Stated rather than implied: a board built from a guide that gave no
        # weighting cannot be scored against the exam.
        "unweighted_domains": sorted(d["domain"] for d in domains.values() if not d["weight"]),
    }


@app.get("/acc/api/quests")
async def quests(classroom_id: str = "", domain: str = "", objective: str = "",
                 limit: int = 10, tenant_id: str = Depends(tenant),
                 member=Depends(member)):
    """Questions to work on next, without their answers.

    The answer never leaves the server until the attempt is marked. A quest
    that ships its own answer key is a quiz you can read.
    """
    import json as _json
    scope = scope_of(classroom_id, tenant_id)
    board = store.pathway(scope)
    by_objective = {o["objective_id"]: o for o in board["objectives"]}
    cleared = {a["quest_id"] for a in store.quest_attempts(scope, member.id) if a["correct"]}

    out = []
    for q in board["quests"]:
        o = by_objective.get(q["objective_id"])
        if o is None or q["quest_id"] in cleared:
            continue
        if domain and o["domain"] != domain:
            continue
        if objective and q["objective_id"] != objective:
            continue
        # The tiles are built here, not on the client. The client is told how
        # many slots to draw and which words are available, and cannot tell
        # which of them are the answer: the bank is the answer's words mixed
        # with words from the wrong options, shuffled. Sending the answer so
        # the client could work out the shape would have handed over the
        # answer key to save a few lines.
        wrong = _json.loads(q["distractors"] or "[]")
        want = [w for w in q["answer"].rstrip(".,").split() if w]
        decoys = []
        for opt in wrong:
            for w in opt.rstrip(".,").split():
                if w and w not in want and w not in decoys:
                    decoys.append(w)
        bank = want + decoys[:max(2, len(want))]
        # Deterministic shuffle from the quest id, so the same scene looks the
        # same to everyone in the room. People talk about these out loud.
        bank.sort(key=lambda w: hashlib.sha256(
            (q["quest_id"] + w).encode()).hexdigest())
        out.append({
            "quest_id": q["quest_id"], "kind": q["kind"], "prompt": q["prompt"],
            "slots": len(want), "bank": bank,
            "domain": o["domain"], "objective": o["title"],
            "objective_id": o["objective_id"],
            "weight": float(o["domain_weight"] or 0),
        })
        if len(out) >= max(1, min(limit, 50)):
            break
    return {"quests": out}


@app.post("/acc/api/pathway")
async def build_pathway(payload: dict, tenant_id: str = Depends(tenant)):
    """Read an uploaded exam guide into a pathway. Returns once a pass is done;
    call again to extend coverage."""
    classroom_id = str(payload.get("classroom_id") or "")
    doc_id = str(payload.get("doc_id") or "")
    if not doc_id:
        raise HTTPException(400, "doc_id is required")
    scope = scope_of(classroom_id, tenant_id)
    room = classroom.Classroom.find(classroom_id) if classroom_id else None
    return await pathway.build_for(
        scope, doc_id, str(payload.get("title") or ""),
        (lambda p: room.note_graph({"kind": "pathway", **p})) if room else None)


@app.get("/acc/api/stops")
async def stops(domain: str, classroom_id: str = "", tenant_id: str = Depends(tenant),
                member=Depends(member)):
    """The stops on one episode's path, in the guide's own order.

    Order matters more than it looks: it is what makes "locked" mean "later in
    the exam guide" rather than a judgement we invented.
    """
    scope = scope_of(classroom_id, tenant_id)
    board = store.pathway(scope)
    quests = {}
    for q in board["quests"]:
        quests.setdefault(q["objective_id"], []).append(q)

    cleared_quests = {a["quest_id"] for a in store.quest_attempts(scope, member.id)
                      if a["correct"]}
    out, cleared = [], []
    for o in board["objectives"]:
        if o["domain"] != domain:
            continue
        mine = quests.get(o["objective_id"], [])
        if not mine:
            continue                       # a stop with nothing to play is not a stop
        out.append({"objective_id": o["objective_id"], "title": o["title"],
                    "quests": len(mine), "ordinal": int(o["ordinal"] or 0)})
        if all(q["quest_id"] in cleared_quests for q in mine):
            cleared.append(o["objective_id"])
    out.sort(key=lambda s: s["ordinal"])
    return {"stops": out, "cleared": cleared}


@app.get("/acc/api/scenery/{name}")
async def scenery(name: str):
    """The illustrated backdrop for an episode.

    Generated once per episode name and cached on disk, because a room should
    look like a place and a place should not be regenerated every time someone
    opens it. Falls back to a plain gradient when no image exists yet, which
    is a softer failure than a broken picture.
    """
    key = hashlib.sha256(name.encode()).hexdigest()[:16]
    path = config.STAGING_DIR / "scenery" / f"{key}.png"
    if path.is_file():
        return FileResponse(path, media_type="image/png")
    return Response(status_code=204)


@app.get("/acc/api/pattern")
async def pattern(classroom_id: str = "", tenant_id: str = Depends(tenant),
                  member=Depends(member)):
    """Not that they get things wrong, but that they keep getting the same step
    wrong. Reported with the numbers behind it, because that is a claim a
    student is entitled to check."""
    scope = scope_of(classroom_id, tenant_id)
    return {**diagnose.pattern(scope, member.id), "coverage": diagnose.coverage(scope)}


@app.post("/acc/api/chain")
async def chain(payload: dict, tenant_id: str = Depends(tenant)):
    """Read a guide's classification schemes, then write questions along them."""
    classroom_id = str(payload.get("classroom_id") or "")
    doc_id = str(payload.get("doc_id") or "")
    if not doc_id:
        raise HTTPException(400, "doc_id is required")
    scope = scope_of(classroom_id, tenant_id)
    if payload.get("scenarios"):
        return await taxonomy.scenarios(scope, doc_id,
                                        int(payload.get("per_axis") or 3))
    return await taxonomy.build_for(scope, doc_id)


@app.get("/acc/api/source")
async def source(chunk_id: str, classroom_id: str = "", tenant_id: str = Depends(tenant)):
    """The passage behind a claim, so "show me where that is said" can be a
    link rather than a promise."""
    scope = scope_of(classroom_id, tenant_id)
    rows = store.table(config.T_CHUNKS).search().where(
        f"tenant_id = '{scope}' AND chunk_id = '{chunk_id}'").limit(1).to_list()
    if not rows:
        return {"doc_id": "", "text": ""}
    r = rows[0]
    return {"doc_id": r["doc_id"], "filename": r["filename"],
            "page": int(r["page"]), "text": r["text"]}


@app.get("/acc/api/posts")
async def posts(classroom_id: str, anchor_kind: str = "", anchor_id: str = "",
                _: str = Depends(tenant)):
    return {"posts": store.list_posts(classroom_id, anchor_kind, anchor_id)}


@app.get("/acc/api/jobs/{job_id}")
async def job(job_id: str):
    row = store.get_job(job_id)
    if not row:
        raise HTTPException(404, "unknown job")
    return row


def _asset_stamp() -> str:
    """A version for the client assets, from their own bytes on disk.

    There is no way to force a reload inside an Activity: no address bar, no
    hard refresh. A stale bundle there is indistinguishable from a bug that was
    never fixed, and it cost a round trip to work that out. Stamping the URLs
    means a rebuilt asset is simply a different asset.
    """
    parts = []
    for name in ("classroom.js", "classroom.css"):
        try:
            st = (STATIC / name).stat()
            parts.append(f"{int(st.st_mtime)}-{st.st_size}")
        except OSError:
            parts.append("0")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:10]


@app.get("/")
@app.get("/acc/classroom")
async def room_page():
    """The room is the product. It is also the Activity's launch URL, which is
    the only page the Embedded App SDK can complete its handshake from."""
    html = (STATIC / "classroom.html").read_text().replace("__V__", _asset_stamp())
    return Response(content=html, media_type="text/html",
                    headers={"Cache-Control": "no-cache"})


@app.get("/acc/overlay")
async def overlay():
    """The upload-and-ask panel, now a companion to the real UI rather than the
    whole Activity."""
    return FileResponse(STATIC / "index.html")


# The live wire. Mounted before the catch-all proxy, which would otherwise
# swallow these paths.
app.include_router(realtime.router)

# /static belongs to the upstream app; ours is namespaced to avoid the clash.
app.mount("/acc-static", StaticFiles(directory=str(STATIC)), name="acc_static")
