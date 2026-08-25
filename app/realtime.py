"""The live wire.

Discord routes traffic and reports who is connected. It synchronises nothing.
Everything the room shares, the page on the stage, the raised hands, the faces,
travels through here.

Two sockets, because the camera cannot live in the Activity iframe:

    Activity iframe ──── /acc/ws/{classroom_id} ────┐
                                                    ├── Classroom
    Companion page  ──── /acc/ws/capture/{pair} ────┘

The Activity socket carries control and receives everything. The companion
socket carries frames one way and nothing else, so a stolen capture link can
publish a face and can never read the room.

Server authoritative throughout. A client sends intents; it never sends state,
and it never names itself. Identity comes from `identity.resolve`, and the one
thing a client is trusted with is its own Discord token.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import secrets
import time
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import config, identity, store
from .classroom import Classroom, Member, Stage

router = APIRouter()

HELLO_TIMEOUT = 10.0
# A control frame is small. Anything larger is either a mistake or an attempt to
# use the room as a pipe, and the frame path has its own, larger, limit.
MAX_TEXT_BYTES = 16 * 1024


# --- capture pairing ---------------------------------------------------------

_PAIRS: dict[str, dict] = {}


def issue_pair(classroom_id: str, member: Member) -> str:
    """A one shot link that binds a camera to a seat.

    The token carries the binding; the companion page asserts nothing. It is
    short lived because it is going to be shown on a screen, and possibly
    photographed off it by whoever else is in the room.
    """
    _reap_pairs()
    token = secrets.token_urlsafe(24)
    _PAIRS[token] = {
        "classroom_id": classroom_id, "member": member,
        "expires": time.monotonic() + config.PAIR_TTL_SECONDS, "used": False,
    }
    return token


def redeem_pair(token: str) -> tuple[str, Member] | None:
    _reap_pairs()
    entry = _PAIRS.get(token)
    if entry is None or entry["used"]:
        return None
    entry["used"] = True                       # one camera per link
    return entry["classroom_id"], entry["member"]


def public_url(ws: WebSocket, path: str) -> str:
    """The address a phone or a system browser can actually reach.

    Inside the Activity the page is served from `<app_id>.discordsays.com`,
    which only resolves for a Discord client. The Host header still carries the
    real mapped host, because Discord's proxy forwards to it, so that is the
    one address that works from outside.
    """
    host = ws.headers.get("host", "")
    forwarded = ws.headers.get("x-forwarded-host", "")
    host = forwarded or host
    scheme = "http" if host.startswith(("localhost", "127.0.0.1")) else "https"
    return f"{scheme}://{host}{path}"


def pair_entry(token: str) -> dict | None:
    """Look at a pair without redeeming it, so rendering a QR does not spend
    the single use the companion socket needs."""
    _reap_pairs()
    entry = _PAIRS.get(token)
    return None if entry is None or entry["used"] else entry


def _reap_pairs() -> None:
    now = time.monotonic()
    for token in [t for t, e in _PAIRS.items() if e["expires"] < now]:
        _PAIRS.pop(token, None)


# --- the activity socket -----------------------------------------------------

async def _pump(ws: WebSocket, room: Classroom, sub) -> None:
    """Drain this subscriber's queue to its socket. Runs until cancelled."""
    while True:
        event = await sub.queue.get()
        await ws.send_text(json.dumps(event))


@router.websocket("/acc/ws/{classroom_id}")
async def classroom_socket(ws: WebSocket, classroom_id: str):
    await ws.accept()

    # Authenticate before the room is touched. A socket that never says hello
    # is dropped rather than left hanging on a worker.
    try:
        raw = await asyncio.wait_for(ws.receive_text(), timeout=HELLO_TIMEOUT)
        hello = json.loads(raw)
        member = await identity.resolve(hello.get("token", ""))
    except (asyncio.TimeoutError, json.JSONDecodeError, identity.NotAuthenticated, KeyError):
        await ws.close(code=4401)
        return

    room = Classroom.get(classroom_id, course_id=str(hello.get("course_id") or ""))
    sub = room.subscribe(member.id)
    room.join(member)
    await ws.send_text(json.dumps(room.snapshot(member.id)))

    pump = asyncio.create_task(_pump(ws, room, sub))
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > MAX_TEXT_BYTES:
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            await _handle(room, member, msg, ws)
    except WebSocketDisconnect:
        pass
    finally:
        pump.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pump
        room.unsubscribe(sub)
        room.leave(member.id)


async def _handle(room: Classroom, member: Member, msg: dict, ws: WebSocket) -> None:
    intent = msg.get("intent")

    if intent == "stage":
        # Only the leader moves the room. Everyone else moving their own view is
        # free mode, which is a client concern and never reaches here.
        if not room.is_leader(member.id):
            return
        room.set_stage(Stage(
            kind=str(msg.get("kind") or "idle"),
            doc_id=str(msg.get("doc_id") or ""),
            filename=str(msg.get("filename") or ""),
            page=max(1, int(msg.get("page") or 1)),
            assignment_id=str(msg.get("assignment_id") or ""),
            title=str(msg.get("title") or ""),
        ))

    elif intent == "mode" and room.is_leader(member.id):
        room.set_mode(str(msg.get("mode") or "follow"))

    elif intent == "hand":
        room.set_hand(member.id, bool(msg.get("raised")))

    elif intent == "camera":
        room.set_camera(member.id, bool(msg.get("on")))

    elif intent == "pair":
        # Hand back a capture link for this member, to open on this machine or
        # to photograph off the screen with a phone.
        token = issue_pair(room.id, member)
        await ws.send_text(json.dumps({
            "event": "pair", "token": token, "url": public_url(ws, f"/acc/capture/{token}"),
        }))

    elif intent == "post":
        text = (msg.get("text") or "").strip()
        if not text:
            return
        row = {
            "post_id": uuid.uuid4().hex,
            "classroom_id": room.id,
            "anchor_kind": str(msg.get("anchor_kind") or "reading"),
            "anchor_id": str(msg.get("anchor_id") or ""),
            "page": int(msg.get("page") or 0),
            "member_id": member.id,
            "member_name": member.name,
            "text": text[:4000],
            "created_at": store.now(),
        }
        store.add_post(row)
        room.publish("post", post=row)

    elif intent == "posts":
        room_posts = store.list_posts(
            room.id, str(msg.get("anchor_kind") or ""), str(msg.get("anchor_id") or ""))
        await ws.send_text(json.dumps({"event": "posts", "posts": room_posts}))

    elif intent == "resync":
        await ws.send_text(json.dumps(room.snapshot(member.id)))


# --- the companion capture socket --------------------------------------------

@router.websocket("/acc/ws/capture/{token}")
async def capture_socket(ws: WebSocket, token: str):
    """One way, frames only.

    This socket exists because the Activity iframe is not granted camera by
    Permissions Policy, so capture has to happen on an origin that is. It can
    publish a face into one seat and can read nothing at all.
    """
    # Checked before the handshake completes. A spent or forged link is refused
    # outright rather than accepted and then hung up on, which would leave a
    # brief window where a socket existed for a seat nobody had claimed.
    redeemed = redeem_pair(token)
    if redeemed is None:
        await ws.close(code=4403)
        return
    await ws.accept()
    classroom_id, member = redeemed
    room = Classroom.get(classroom_id)
    room.set_camera(member.id, True)
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > config.MAX_FRAME_BYTES:
                continue
            if not raw.startswith("data:image/"):
                continue
            room.relay_frame(member.id, raw)
    except WebSocketDisconnect:
        pass
    finally:
        room.set_camera(member.id, False)
