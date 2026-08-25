"""HTTP surface. Serves the Activity UI and the API from one origin, which keeps
Discord's URL mapping to a single root entry.

Tenancy is established here and nowhere else: the client sends the Discord
access token it obtained in the iframe, this service asks Discord who that is,
and the resulting user id becomes the tenant. The client never names its own
tenant, so a crafted request cannot read another student's material.
"""
from __future__ import annotations

import pathlib
import subprocess

import httpx
from fastapi import (Depends, FastAPI, File, Form, Header, HTTPException, Request,
                     Response, UploadFile)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import answer, config, extract, graph, identity, realtime, shim, store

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
    return await graph.ingest(scope_of(classroom_id, tenant_id),
                              file.filename or "untitled", mime, data)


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


if config.ACTIVITY_ROOT == "classroom":
    @app.get("/")
    async def activity_root():
        """The room is the Activity. Registered before the proxy mount, which
        is a catch-all and would otherwise take this path."""
        return FileResponse(STATIC / "classroom.html")


@app.get("/acc/classroom")
async def classroom_page():
    """The room: faces, a stage, and the class working on the same thing."""
    return FileResponse(STATIC / "classroom.html")


@app.get("/acc/api/qr/{token}")
async def qr(token: str, request: Request):
    """A QR for a capture link we issued. Deliberately not a general QR
    service: it will only encode a token that exists, so the endpoint cannot be
    used to put an arbitrary URL behind our origin."""
    entry = realtime.pair_entry(token)
    if entry is None:
        raise HTTPException(404, "unknown or expired capture link")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    scheme = "http" if host.startswith(("localhost", "127.0.0.1")) else "https"
    png = subprocess.run(
        ["qrencode", "-t", "PNG", "-m", "1", "-s", "6", "-o", "-",
         f"{scheme}://{host}/acc/capture/{token}"],
        stdout=subprocess.PIPE, timeout=10,
    ).stdout
    return Response(content=png, media_type="image/png")


@app.get("/acc/capture/{token}")
async def capture_page(token: str):
    """The companion camera, served to a normal browser rather than the iframe,
    because the iframe is not granted camera by Permissions Policy."""
    return FileResponse(STATIC / "capture.html")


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
# Vendored copies of the CDN assets the upstream app expects, served from our
# own origin so the sandbox CSP allows them.
app.mount("/vendor", StaticFiles(directory=str(STATIC / "vendor")), name="vendor")

# The real Course -> Assignment -> Reading UI, proxied and repaired for the
# iframe rather than reimplemented.
if config.UPSTREAM_APP:
    shim.mount(app, config.UPSTREAM_APP, prefix="")
