"""Reverse proxy that makes an existing server-rendered app iframeable as a
Discord Activity, without editing that app.

The Accelerator already has the Course -> Assignment -> Reading UI. Rebuilding it
inside the Activity would be a second implementation to keep in sync, so this
serves the real app through Discord's proxy instead and repairs the three things
a third-party iframe breaks. Everything happens on the response, so the upstream
application is untouched and its own deployment keeps working unchanged.

  1. **Session cookies.** Starlette's SessionMiddleware defaults to
     SameSite=Lax, which browsers refuse to send inside a cross-site iframe.
     Every request would arrive logged out. Rewritten to SameSite=None; Secure.

  2. **CDN assets.** The Activity sandbox CSP blocks every host that is not the
     app's own proxy, and this app pulls htmx from unpkg. htmx is load-bearing:
     without it the pages render and nothing responds. Those tags are rewritten
     to local copies.

  3. **Frame headers.** Any X-Frame-Options in the chain blanks the iframe with
     no console error.

It also injects one thing that is ours rather than a repair: a way into the
classroom. The upstream app has no idea the classroom exists and should not
have to; a single anchor is the whole integration surface between the app we
proxy and the room we run.
"""
from __future__ import annotations

import re

import httpx
from fastapi import Request
from fastapi.responses import Response

# Hosts the sandbox will block, mapped to the local copy served from /vendor.
VENDORED: dict[str, str] = {
    "https://unpkg.com/htmx.org@1.9.10": "/vendor/htmx.min.js",
    "https://unpkg.com/@phosphor-icons/web@2.1.1": "/vendor/phosphor.js",
}

# Google Fonts cannot be rewritten one-to-one because the stylesheet then pulls
# font binaries from a second host. Dropped entirely; the app's own font stack
# takes over.
_FONT_TAG = re.compile(
    r'<link[^>]+(?:fonts\.googleapis\.com|fonts\.gstatic\.com)[^>]*>', re.I)

# The only markup this module adds rather than repairs. Kept to one element so
# the proxied app stays recognisably itself.
_ENTER_ROOM = """<a href="/acc/classroom" id="acc-enter-room">Enter classroom</a>
<script>
// Carry Discord's launch query string across the navigation. The Embedded App
// SDK reads frame_id and instance_id out of location.search, so a plain link
// to another path leaves the next page unable to talk to Discord at all, and
// it fails by hanging rather than by erroring.
(() => {
  const a = document.getElementById('acc-enter-room');
  if (a && location.search) a.href = '/acc/classroom' + location.search;
})();
</script>
<style>
#acc-enter-room {
  position: fixed; right: 18px; bottom: 18px; z-index: 2147483000;
  background: #5865f2; color: #fff; text-decoration: none;
  font: 600 13px/1 ui-sans-serif, system-ui, sans-serif;
  padding: 11px 16px; border-radius: 999px;
  box-shadow: 0 4px 14px #0006;
}
#acc-enter-room:hover { filter: brightness(1.08); }
</style>"""

_HOP_BY_HOP = {
    "content-encoding", "content-length", "transfer-encoding", "connection",
    "keep-alive", "upgrade",
}


def _rewrite_html(body: bytes) -> bytes:
    text = body.decode("utf-8", errors="replace")
    for remote, local in VENDORED.items():
        text = text.replace(remote, local)
    text = _FONT_TAG.sub("", text)
    text = text.replace("</body>", _ENTER_ROOM + "</body>", 1)
    return text.encode("utf-8")


def _rewrite_cookie(value: str) -> str:
    """Force SameSite=None; Secure so the browser keeps the session inside the
    iframe. Without Secure, SameSite=None is rejected outright."""
    parts = [p.strip() for p in value.split(";") if p.strip()]
    kept = [p for p in parts if not p.lower().startswith("samesite=")
            and p.lower() != "secure"]
    kept.extend(["SameSite=None", "Secure"])
    return "; ".join(kept)


def mount(app, upstream: str, prefix: str = "/app") -> None:
    """Serve `upstream` under `prefix`, repaired for the Activity sandbox."""

    @app.api_route(prefix + "{path:path}",
                   methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def proxy(path: str, request: Request):
        target = upstream.rstrip("/") + (path or "/")
        headers = {
            k: v for k, v in request.headers.items()
            if k.lower() not in {"host", "accept-encoding", "content-length"}
        }
        body = await request.body()

        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            upstream_response = await client.request(
                request.method, target, headers=headers, content=body,
                params=dict(request.query_params),
            )

        out = {k: v for k, v in upstream_response.headers.items()
               if k.lower() not in _HOP_BY_HOP and k.lower() != "set-cookie"}
        out.pop("X-Frame-Options", None)
        out.pop("x-frame-options", None)

        content = upstream_response.content
        if "text/html" in upstream_response.headers.get("content-type", ""):
            content = _rewrite_html(content)

        # Keep redirects inside the proxied prefix, or the iframe navigates to
        # an origin the sandbox will not load.
        location = upstream_response.headers.get("location")
        if location and location.startswith("/"):
            out["location"] = prefix + location

        response = Response(
            content=content, status_code=upstream_response.status_code,
            headers=out,
            media_type=upstream_response.headers.get("content-type"),
        )
        for raw in upstream_response.headers.get_list("set-cookie"):
            response.headers.append("set-cookie", _rewrite_cookie(raw))
        return response
