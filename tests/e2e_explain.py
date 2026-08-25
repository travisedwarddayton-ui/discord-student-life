"""One student selects a passage, and the whole room gets the explanation.

This is the gesture the product is built around, so the things worth checking
are not that a model replied. They are that the other person in the room sees
the question before the answer exists, that the answer cites the material, that
"just me" really is just them, and that the explanation lands in the discussion
record attributed to the model rather than to a student.

Real document, real model, real tables. Only `identity.resolve` is stubbed,
because the alternative is two live Discord accounts.

    tests/e2e_explain.py
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import api, classroom, config, graph, identity, store  # noqa: E402

ROOM = "explain-test:room"
SCOPE = f"{config.CLASSROOM_PREFIX}:{ROOM}"
SOURCE = Path("/home/deathstar/Grounded-Learning.pdf")

PEOPLE = {
    "tok-ada": classroom.Member(id="3001", name="Ada"),
    "tok-alan": classroom.Member(id="3002", name="Alan"),
}


async def _fake_resolve(token: str) -> classroom.Member:
    member = PEOPLE.get((token or "").removeprefix("Bearer ").strip())
    if member is None:
        raise identity.NotAuthenticated("unknown test token")
    return member


identity.resolve = _fake_resolve

_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4)
ok = 0
bad = 0


def check(label: str, condition: bool, detail: object = "") -> None:
    global ok, bad
    if condition:
        ok += 1
        print(f"  PASS  {label}")
    else:
        bad += 1
        print(f"  FAIL  {label} {detail}")


def recv(ws, timeout: float = 90.0) -> dict:
    """Generous, because an explanation is a real generation on a card that is
    also doing other work. A stall still fails rather than hangs."""
    try:
        return json.loads(_POOL.submit(ws.receive_text).result(timeout=timeout))
    except concurrent.futures.TimeoutError:
        return {"event": "__timeout__"}


def wait_for(ws, event: str, limit: int = 12) -> dict | None:
    for _ in range(limit):
        m = recv(ws)
        if m.get("event") == "__timeout__":
            return None
        if m.get("event") == event:
            return m
    return None


async def setup() -> str:
    doc = await graph.ingest(SCOPE, "Grounded-Learning.pdf", "application/pdf",
                             SOURCE.read_bytes())
    return doc["doc_id"]


def main() -> int:
    print("\nSelect a passage, explain it to the room\n")
    t0 = time.time()
    doc_id = asyncio.run(setup())
    passages = store.chunks_for(SCOPE, doc_id)
    check("the room has material to read", bool(passages))
    selection = passages[0]["text"][:220]

    client = TestClient(api.app)
    with client.websocket_connect(f"/acc/ws/{ROOM}") as ada:
        ada.send_text(json.dumps({"token": "tok-ada"}))
        recv(ada)
        with client.websocket_connect(f"/acc/ws/{ROOM}") as alan:
            alan.send_text(json.dumps({"token": "tok-alan"}))
            recv(alan)

            # --- shared, which is the default ---------------------------------
            ada.send_text(json.dumps({
                "intent": "explain", "text": selection, "doc_id": doc_id, "page": 1}))

            heard = wait_for(alan, "explaining")
            check("the other student sees the question before the answer exists",
                  heard is not None and heard.get("by") == "Ada", heard)
            check("and sees which passage was selected",
                  heard is not None and heard["selection"][:40] == selection[:40])

            got = wait_for(alan, "explained")
            check("the other student gets the explanation",
                  got is not None and not got.get("failed"),
                  (got or {}).get("detail"))
            if got and not got.get("failed"):
                print(f"  ...  {got['answer'][:150].strip()}...")
                check("the explanation is substantial rather than a restatement",
                      len(got["answer"]) > 120, len(got["answer"]))
                check("it cites the material it came from",
                      bool(got.get("citations")), got.get("citations"))

            # --- and the record ------------------------------------------------
            # The room is told before the write lands, on purpose: the answer
            # reaching the students matters more than the record being
            # instantaneous. So this is eventual, not immediate.
            explanations = []
            for _ in range(20):
                explanations = [p for p in store.list_posts(ROOM)
                                if p["member_id"] == "assistant"]
                if explanations:
                    break
                time.sleep(0.25)
            check("the explanation is kept in the discussion record",
                  len(explanations) == 1, len(explanations))
            check("attributed to the model, never to the student",
                  bool(explanations) and explanations[0]["member_id"] == "assistant"
                  and "Ada" in explanations[0]["member_name"],
                  explanations[0]["member_name"] if explanations else None)

            # --- just me ---------------------------------------------------------
            alan.send_text(json.dumps({
                "intent": "explain", "text": passages[1]["text"][:200],
                "doc_id": doc_id, "page": 1, "private": True}))
            mine = wait_for(alan, "explained")
            check("a private explanation reaches the person who asked",
                  mine is not None and not mine.get("failed"), (mine or {}).get("detail"))
            leaked = wait_for(ada, "explained", limit=3)
            check("and reaches nobody else", leaked is None, leaked)
            check("a private explanation is not written to the record",
                  len([p for p in store.list_posts(ROOM)
                       if p["member_id"] == "assistant"]) == 1)

    # --- tidy up ---------------------------------------------------------------
    for d in store.list_documents(SCOPE):
        store.delete_document(SCOPE, d["doc_id"])
    store.table(config.T_POSTS).delete(f"classroom_id = '{ROOM}'")
    store.table(config.T_NODES).delete(f"scope = '{SCOPE}'")
    store.refresh_catalog()
    classroom.Classroom._rooms.pop(ROOM, None)
    check("the test room is removed from the lakehouse",
          not store.list_posts(ROOM) and not store.list_documents(SCOPE))

    print(f"\n{ok} passed, {bad} failed  ({time.time() - t0:.0f}s)\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
