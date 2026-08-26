"""Can someone actually play it?

Not "does the endpoint return 200". The things that decide whether this is a
game or a quiz with a progress bar:

  * the board is sized by the exam's own weighting, not by ours
  * a question never ships its own answer key
  * marking happens on the server, so a client cannot mark itself correct
  * the attempt is recorded, because the attempt is the entire dataset
  * a cleared question stops being served
  * the room sees that someone answered and never what they chose
  * a wrong answer can point at the sentence that settles it
  * and, when the question sits on a scheme, says which step of the reasoning
    broke — over the socket, which is the only place a student ever sees it

Real board, real tables, real sockets. Only `identity.resolve` is stubbed.

    tests/e2e_gameplay.py
"""
from __future__ import annotations

import concurrent.futures
import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import api, classroom, config, diagnose, experiment, identity, store  # noqa: E402

# Half the confusions have the diagnosis withheld so its effect can be measured
# (app/experiment.py), and whether this test's member falls in that half is a
# hash. Left on, the checks below would pass or fail depending on the member id,
# which is the definition of a flaky test. So the experiment is off here and the
# engine's own behaviour is what gets checked; that the withholding works, and
# that the two arms actually differ, is tests/impact_estimator.py.
experiment.RUNNING = False

# The room whose board to play. Defaults to the Security+ one, because that is
# the board the reasoning engine is built against; pass another as argv[1].
ROOM = sys.argv[1] if len(sys.argv) > 1 else "secplus"
SCOPE = f"{config.CLASSROOM_PREFIX}:{ROOM}"

PEOPLE = {
    "tok-ada": classroom.Member(id="4001", name="Ada"),
    "tok-alan": classroom.Member(id="4002", name="Alan"),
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


def recv(ws, timeout: float = 20.0) -> dict:
    try:
        return json.loads(_POOL.submit(ws.receive_text).result(timeout=timeout))
    except concurrent.futures.TimeoutError:
        return {"event": "__timeout__"}


def wait_for(ws, event: str, limit: int = 10) -> dict | None:
    for _ in range(limit):
        m = recv(ws)
        if m.get("event") == "__timeout__":
            return None
        if m.get("event") == event:
            return m
    return None


def main() -> int:
    print("\nPlaying the pathway\n")
    client = TestClient(api.app)
    auth = {"Authorization": "Bearer tok-ada"}

    board = client.get(f"/acc/api/board?classroom_id={ROOM}", headers=auth).json()
    check("there is a board to play", bool(board["domains"]), board.get("domains"))
    if not board["domains"]:
        print(f"\nNo pathway built for {SCOPE} yet. Build one, or pass a room "
              f"name as the first argument.\n")
        return 1

    weights = {d["domain"]: d["weight"] for d in board["domains"]}
    print(f"  ...  {len(board['domains'])} domains, {board['quests']} questions, "
          f"weights {sorted(weights.values(), reverse=True)}")
    check("the board is sized by the guide's own weighting",
          all(w > 0 for w in weights.values()) and 95 <= sum(weights.values()) <= 105,
          weights)
    check("domains are ordered by what the exam is worth",
          [d["weight"] for d in board["domains"]]
          == sorted((d["weight"] for d in board["domains"]), reverse=True))

    served = client.get(f"/acc/api/quests?classroom_id={ROOM}&limit=5", headers=auth).json()
    quests = served["quests"]
    check("questions are served to play", bool(quests), served)
    if not quests:
        return 1

    first = quests[0]
    check("a question never ships its answer key",
          "answer" not in first and "why" not in first and "distractors" not in first,
          sorted(first))
    check("it says how many tiles to build, without saying which",
          first["slots"] >= 1 and len(first["bank"]) > first["slots"],
          {"slots": first.get("slots"), "bank": first.get("bank")})
    check("the bank cannot be solved by taking the first N tiles",
          len(set(first["bank"])) == len(first["bank"]), first["bank"])
    check("it says which objective it belongs to",
          bool(first["objective"]) and bool(first["domain"]))

    # --- marking is the server's job -----------------------------------------
    with client.websocket_connect(f"/acc/ws/{ROOM}") as ada:
        ada.send_text(json.dumps({"token": "tok-ada"}))
        recv(ada)
        with client.websocket_connect(f"/acc/ws/{ROOM}") as alan:
            alan.send_text(json.dumps({"token": "tok-alan"}))
            recv(alan)

            wrong = "definitely not the answer, chosen to be marked wrong"
            ada.send_text(json.dumps({
                "intent": "quest_answer", "quest_id": first["quest_id"],
                "chosen": wrong, "seconds": 4.0}))
            marked = wait_for(ada, "quest_marked")
            check("the server marks the attempt", marked is not None, marked)
            check("and a made up answer is marked wrong",
                  marked is not None and marked["correct"] is False, marked)
            check("the correct answer comes back only after answering",
                  marked is not None and bool(marked.get("answer")))
            check("with the passage that settles it",
                  marked is not None and bool(marked.get("chunk_id"))
                  and marked["span"][1] > marked["span"][0], (marked or {}).get("span"))

            heard = wait_for(alan, "quest_progress")
            check("the room hears that someone answered",
                  heard is not None and heard.get("by") == "Ada", heard)
            check("but never what they chose",
                  heard is not None and "chosen" not in heard and "answer" not in heard,
                  heard)

            # --- which step broke, delivered to the client --------------------
            # The diagnosis being correct in `diagnose.diagnose` proves nothing
            # a student benefits from. It has to survive the socket, which is
            # the only path it ever travels in the product.
            picked = None
            for cand in client.get(
                    f"/acc/api/quests?classroom_id={ROOM}&limit=50",
                    headers=auth).json()["quests"]:
                # Not the question the marking checks above are counting
                # attempts on: two blocks answering the same quest makes the
                # attempt tally read 4 and the failure look like a marking bug.
                if cand["quest_id"] == first["quest_id"]:
                    continue
                # A real distractor that actually produces a diagnosis. Not an
                # invented string, since the engine is deliberately silent
                # about options nobody offered; and not merely a labelled
                # question, since a question can carry labels whose schemes
                # never meet and so can never name a step.
                other = next(
                    (lab["option"] for lab in store.labels_for(SCOPE, cand["quest_id"])
                     if diagnose.diagnose(SCOPE, cand["quest_id"],
                                          lab["option"])["explained"]), None)
                if other:
                    picked = (cand, other)
                    break
            check("a question that sits on a scheme is on the board",
                  picked is not None)
            if picked is not None:
                cand, distractor = picked
                ada.send_text(json.dumps({
                    "intent": "quest_answer", "quest_id": cand["quest_id"],
                    "chosen": distractor, "seconds": 6.0}))
                diag = wait_for(ada, "quest_marked")
                steps = (diag or {}).get("diagnosis") or []
                check("a wrong answer arrives with the step that broke",
                      bool(steps), diag)
                if steps:
                    print(f"  ...  {steps[0]['says']}")
                    check("named as a scheme, with both sides of the confusion",
                          bool(steps[0].get("axis"))
                          and steps[0].get("chose") != steps[0].get("needed"),
                          steps[0])
                ada.send_text(json.dumps({
                    "intent": "quest_answer", "quest_id": cand["quest_id"],
                    "chosen": diag["answer"], "seconds": 6.0}))
                good = wait_for(ada, "quest_marked")
                check("and a correct answer carries no diagnosis at all",
                      good is not None and good["correct"]
                      and not good.get("diagnosis"), good)

            # --- asking about the material, and what it costs ----------------
            ada.send_text(json.dumps({"intent": "ask",
                                      "text": "what is this objective about?"}))
            pending = wait_for(ada, "asking")
            check("asking shows immediately", pending is not None, pending)
            answered = wait_for(ada, "answered", limit=14)
            check("the question is answered from the material",
                  answered is not None and not answered.get("failed"),
                  (answered or {}).get("detail"))
            check("and it either cites the material or declines",
                  answered is not None
                  and (bool(answered.get("citations")) or answered.get("declined")),
                  answered)
            leaked = wait_for(alan, "answered", limit=3)
            check("asking is private to the person playing", leaked is None, leaked)

            # Now the right answer, taken from what the server just disclosed.
            ada.send_text(json.dumps({
                "intent": "quest_answer", "quest_id": first["quest_id"],
                "chosen": marked["answer"], "seconds": 9.0, "helped": True}))
            second = wait_for(ada, "quest_marked")
            check("the right answer is marked right",
                  second is not None and second["correct"] is True, second)
            check("and the attempt carries that help was used",
                  second is not None and second.get("helped") is True, second)

    # --- the record ----------------------------------------------------------
    attempts = []
    for _ in range(20):
        attempts = [a for a in store.quest_attempts(SCOPE, "4001")
                    if a["quest_id"] == first["quest_id"]]
        if len(attempts) >= 2:
            break
        time.sleep(0.25)
    check("both attempts are recorded", len(attempts) == 2, len(attempts))
    check("with how long each took",
          all(float(a["seconds"]) > 0 for a in attempts),
          [a["seconds"] for a in attempts])
    check("and which was right",
          sorted(bool(a["correct"]) for a in attempts) == [False, True],
          [a["correct"] for a in attempts])
    check("and whether it was unaided, which is what the third star costs",
          any(bool(a["helped"]) for a in attempts),
          [a["helped"] for a in attempts])

    after = client.get(f"/acc/api/quests?classroom_id={ROOM}&limit=50",
                       headers=auth).json()["quests"]
    check("a cleared question stops being served",
          first["quest_id"] not in {q["quest_id"] for q in after})

    progressed = client.get(f"/acc/api/board?classroom_id={ROOM}", headers=auth).json()
    check("the board counts it as cleared", progressed["cleared"] >= 1,
          progressed["cleared"])

    # --- tidy up --------------------------------------------------------------
    store.table(config.T_QUEST_RUNS).delete(f"scope = '{SCOPE}'")
    classroom.Classroom._rooms.pop(ROOM, None)
    check("the test attempts are removed",
          not store.quest_attempts(SCOPE, "4001"))

    print(f"\n{ok} passed, {bad} failed\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
