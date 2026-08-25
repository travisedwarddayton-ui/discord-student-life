"""The live wire.

Discord routes traffic and reports who is connected. It synchronises nothing.
Everything the room shares, the page on the stage and the raised hands, travels
through here.

Faces and voices are deliberately not here. Live video cannot be captured from
inside an Activity at all, and Discord's own voice channel already carries both
better than we could. The room shows who is present; the channel shows them.

Server authoritative throughout. A client sends intents; it never sends state,
and it never names itself. Identity comes from `identity.resolve`, and the one
thing a client is trusted with is its own Discord token.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import answer, config, identity, store
from .classroom import Classroom, Member, Stage

router = APIRouter()

HELLO_TIMEOUT = 10.0
# Every message here is a small control message. Anything larger is either a
# mistake or an attempt to use the room as a pipe.
MAX_TEXT_BYTES = 16 * 1024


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
            try:
                await _handle(room, member, msg, ws)
            except Exception as exc:
                # A failing intent is a failed action, not a reason to throw a
                # student out of the room. Left unguarded, one lakehouse hiccup
                # closes the socket and everyone else waits forever for an
                # event that is never coming.
                print(f"[classroom] intent {msg.get('intent')!r} failed: {exc!r}", flush=True)
                await ws.send_text(json.dumps(
                    {"event": "error", "intent": msg.get("intent"), "detail": str(exc)[:300]}))
    except WebSocketDisconnect:
        pass
    finally:
        pump.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await pump
        room.unsubscribe(sub)
        room.leave(member.id)


def scope_for(room: Classroom) -> str:
    """The room's shelf. Material belongs to the class, not to whoever opened
    the file, which is why an explanation can cite something someone else
    uploaded."""
    return f"{config.CLASSROOM_PREFIX}:{room.id}"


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
        # The lakehouse write is synchronous, and this handler runs on the
        # event loop that serves every socket in the room. Left inline, one
        # student posting stalls everyone else's page turns until the write
        # lands, and two writing at once can stall the room for seconds.
        await asyncio.to_thread(store.add_post, row)
        room.publish("post", post=row)

    elif intent == "posts":
        room_posts = await asyncio.to_thread(
            store.list_posts, room.id,
            str(msg.get("anchor_kind") or ""), str(msg.get("anchor_id") or ""))
        await ws.send_text(json.dumps({"event": "posts", "posts": room_posts}))

    elif intent == "explain":
        # Selecting a passage and asking what it means is the room's main
        # gesture. It is shared by default: the value of doing this together
        # is that everyone sees the question and the answer, not just whoever
        # happened to highlight the sentence.
        selection = (msg.get("text") or "").strip()
        if not selection:
            return
        private = bool(msg.get("private"))
        pending = {"by": member.name, "by_id": member.id,
                   "selection": selection[:400],
                   "doc_id": str(msg.get("doc_id") or ""),
                   "page": int(msg.get("page") or 0)}
        if private:
            await ws.send_text(json.dumps({"event": "explaining", **pending}))
        else:
            room.publish("explaining", **pending)

        try:
            result = await answer.explain(
                scope_for(room), selection, pending["doc_id"], pending["page"])
        except Exception as exc:
            payload = {"event": "explained", "failed": True,
                       "detail": str(exc)[:200], **pending}
            await ws.send_text(json.dumps(payload))
            return

        payload = {**pending, **result}
        if private:
            await ws.send_text(json.dumps({"event": "explained", **payload}))
            return
        room.publish("explained", **payload)
        # Kept, because an explanation the room worked through is part of what
        # the session produced. Attributed to the model, never to a student,
        # and it goes in the discussion record and nowhere near the corpus.
        row = {
            "post_id": uuid.uuid4().hex, "classroom_id": room.id,
            "anchor_kind": "reading", "anchor_id": pending["doc_id"],
            "page": pending["page"], "member_id": "assistant",
            "member_name": f"Explanation for {member.name}",
            "text": result["answer"][:4000], "created_at": store.now(),
        }
        await asyncio.to_thread(store.add_post, row)

    elif intent == "resync":
        await ws.send_text(json.dumps(room.snapshot(member.id)))

