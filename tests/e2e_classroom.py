"""Two students in one room, exercised against the real service.

Everything here is real except the identity lookup: `identity.resolve` is the
one seam that would otherwise require two live Discord accounts and their
tokens. It is replaced with a map from token to member, which is exactly what
the real implementation returns, and nothing else is stubbed. The rooms, the
sockets, the sequence numbers and the lakehouse writes are the shipping ones.

    tests/e2e_classroom.py
"""
from __future__ import annotations

import json
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from app import api, classroom, config, identity, realtime, store  # noqa: E402

ROOM = "test-guild:test-channel"
PEOPLE = {
    "tok-ada": classroom.Member(id="1001", name="Ada"),
    "tok-alan": classroom.Member(id="1002", name="Alan"),
}


async def _fake_resolve(token: str) -> classroom.Member:
    member = PEOPLE.get((token or "").removeprefix("Bearer ").strip())
    if member is None:
        raise identity.NotAuthenticated("unknown test token")
    return member


identity.resolve = _fake_resolve

ok = 0
bad = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global ok, bad
    if condition:
        ok += 1
        print(f"  PASS  {label}")
    else:
        bad += 1
        print(f"  FAIL  {label} {detail}")


def drain(ws, event: str, until=None, limit: int = 12) -> dict | None:
    """Read until the named event satisfies `until`.

    A room emits a roster on every arrival, departure and raised hand, so the
    first roster after an action is usually the wrong one. Waiting for the
    state under test rather than for the next event of that type is what keeps
    this from asserting against stale traffic.
    """
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        if msg.get("event") == event and (until is None or until(msg)):
            return msg
    return None


def collect(ws, event: str, count: int, limit: int = 16) -> list[dict]:
    """Two sockets writing at once arrive in no guaranteed order, so gather
    both and compare sets rather than pinning an order the server never
    promised."""
    out = []
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        if msg.get("event") == event:
            out.append(msg)
            if len(out) == count:
                break
    return out


def main() -> int:
    client = TestClient(api.app)
    print("\nTwo students, one classroom\n")

    with client.websocket_connect(f"/acc/ws/{ROOM}") as ada:
        ada.send_text(json.dumps({"token": "tok-ada", "course_id": "course-42"}))
        snap = json.loads(ada.receive_text())
        check("first student gets a snapshot", snap["event"] == "snapshot", snap)
        check("first in the room leads", snap["leader"] == "1001", snap.get("leader"))
        check("course arrives as data, not code", snap["course_id"] == "course-42")

        with client.websocket_connect(f"/acc/ws/{ROOM}") as alan:
            alan.send_text(json.dumps({"token": "tok-alan"}))
            snap2 = json.loads(alan.receive_text())
            check("second student joins the same room object",
                  snap2["classroom_id"] == ROOM and len(snap2["roster"]) == 2,
                  snap2.get("roster"))
            check("second student does not become leader", snap2["leader"] == "1001")

            roster = drain(ada, "roster", lambda m: len(m["roster"]) == 2)
            check("the room is told someone arrived", roster is not None)

            # --- the stage ---------------------------------------------------
            ada.send_text(json.dumps({
                "intent": "stage", "kind": "reading", "doc_id": "doc-1",
                "filename": "Aristotle.pdf", "page": 3}))
            stage = drain(alan, "stage")
            check("the presenter moves everyone's stage",
                  stage is not None and stage["stage"]["page"] == 3
                  and stage["stage"]["doc_id"] == "doc-1", stage)

            # A student may not drive the room.
            alan.send_text(json.dumps({
                "intent": "stage", "kind": "reading", "doc_id": "doc-hijack", "page": 99}))
            alan.send_text(json.dumps({"intent": "hand", "raised": True}))
            after = drain(ada, "roster", lambda m: any(p["hand"] for p in m["roster"]))
            check("a student cannot move the stage",
                  classroom.Classroom.get(ROOM).stage.doc_id == "doc-1",
                  classroom.Classroom.get(ROOM).stage.doc_id)
            check("a raised hand reaches the room", after is not None)

            # --- many people on one assignment -------------------------------
            ada.send_text(json.dumps({
                "intent": "post", "anchor_kind": "assignment", "anchor_id": "asg-1",
                "page": 3, "text": "The frame tale is a survival strategy."}))
            alan.send_text(json.dumps({
                "intent": "post", "anchor_kind": "assignment", "anchor_id": "asg-1",
                "page": 3, "text": "Said would call that Orientalism."}))
            seen_by_alan = {m["post"]["member_name"] for m in collect(alan, "post", 2)}
            seen_by_ada = {m["post"]["member_name"] for m in collect(ada, "post", 2)}
            check("both students see both posts live",
                  seen_by_alan == {"Ada", "Alan"}, seen_by_alan)
            check("and the same is true the other way",
                  seen_by_ada == {"Ada", "Alan"}, seen_by_ada)

            saved = store.list_posts(ROOM, "assignment", "asg-1")
            check("both posts are durable, not just relayed", len(saved) == 2, len(saved))
            check("posts keep who said them",
                  {p["member_name"] for p in saved} == {"Ada", "Alan"})

            # --- the camera --------------------------------------------------
            ada.send_text(json.dumps({"intent": "pair"}))
            pair = drain(ada, "pair")
            check("a capture link is issued for the seat", pair is not None and pair["token"])
            check("the link is absolute, so a phone can reach it",
                  pair is not None and pair["url"].startswith("http"), pair)

            token = pair["token"]
            with client.websocket_connect(f"/acc/ws/capture/{token}") as cam:
                frame = "data:image/jpeg;base64,/9j/TEST"
                cam.send_text(frame)
                relayed = drain(alan, "frame")
                check("a face relays from the companion into the room",
                      relayed is not None and relayed["member_id"] == "1001"
                      and relayed["data"] == frame, relayed)

            spent = False
            try:
                with client.websocket_connect(f"/acc/ws/capture/{token}") as again:
                    again.send_text("data:image/jpeg;base64,SECOND")
                    again.receive_text()
            except Exception:
                spent = True
            check("a capture link is single use", spent)

            # --- sequencing ---------------------------------------------------
            room = classroom.Classroom.get(ROOM)
            check("events are sequenced so a client can detect a gap", room.seq > 0, room.seq)

        # alan's context has closed
        left = drain(ada, "roster", lambda m: len(m["roster"]) == 1)
        check("leaving updates the room", left is not None)

    check("the room empties when the last person leaves",
          not classroom.Classroom.get(ROOM).presence,
          classroom.Classroom.get(ROOM).presence)

    # --- tidy up ------------------------------------------------------------
    store.table(config.T_POSTS).delete(f"classroom_id = '{ROOM}'")
    classroom.Classroom._rooms.pop(ROOM, None)
    check("test posts removed from the lakehouse", not store.list_posts(ROOM))

    print(f"\n{ok} passed, {bad} failed\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
