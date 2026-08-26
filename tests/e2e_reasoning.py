"""Does it actually diagnose, and does it stay quiet when it cannot?

The product claim is not "the answers are right". It is that a wrong answer
gets told **which step of the reasoning broke**. That claim has three ways of
being hollow, and this checks all three:

  * the schemes are invented rather than read out of the guide
  * the diagnosis is produced by guessing when nothing supports one
  * it sounds confident about questions that cannot distinguish anything

The third is the quiet one. A question whose options are all the same kind can
be marked right or wrong and can say nothing about why, and a system that
produces a sentence anyway is worse than one that says nothing, because a
student will change how they reason to match it.

Real board, real tables, no model at diagnosis time.

    tests/e2e_reasoning.py [scope]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, diagnose, kgraph, store  # noqa: E402

SCOPE = sys.argv[1] if len(sys.argv) > 1 else "classroom:secplus"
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


def main() -> int:
    print("\nWhich step broke\n")

    # --- the schemes come from the guide, not from us ------------------------
    axes = store.axes_in_scope(SCOPE)
    check("the guide's own schemes were read", bool(axes), len(axes))
    if not axes:
        return 1
    print(f"  ...  {', '.join(a['name'] for a in axes)}")

    ungrounded = []
    for a in axes:
        passage = store.chunk_text(SCOPE, a["chunk_id"])
        for v in json.loads(a["values"]):
            if not kgraph.span_of(passage, v):
                ungrounded.append(f"{a['name']}/{v}")
    check("every value of every scheme is written in the guide",
          not ungrounded, ungrounded[:4])
    check("each scheme points at where it is stated",
          all(a["span_end"] > a["span_start"] for a in axes))

    # --- the board can actually diagnose -------------------------------------
    cov = diagnose.coverage(SCOPE)
    print(f"  ...  {cov['diagnosable']} of {cov['quests']} questions can diagnose")
    check("there are questions to play", cov["quests"] > 0, cov)
    check("and they can say why an answer was wrong",
          cov["diagnosable"] >= cov["quests"] * 0.8,
          f"{cov['diagnosable']}/{cov['quests']}")

    board = store.pathway(SCOPE)
    quests = board["quests"]

    # --- a wrong answer names the step ---------------------------------------
    # A question that HAS labels is not the same as one that can diagnose: the
    # answer and the wrong option have to sit on the same scheme and differ on
    # it. Selecting on the weaker property picked a recall question whose
    # answer was labelled on one scheme and whose distractors were on another,
    # and the silence that produced is correct behaviour being read as a bug.
    sample = None
    for q in quests:
        for option in json.loads(q["distractors"] or "[]"):
            if diagnose.diagnose(SCOPE, q["quest_id"], option)["explained"]:
                sample = (q, option)
                break
        if sample:
            break
    check("a question with wrong options exists", sample is not None)
    if sample is None:
        return 1
    q, wrong_option = sample

    d = diagnose.diagnose(SCOPE, q["quest_id"], wrong_option)
    check("a wrong answer produces a diagnosis", d["explained"], d)
    if d["explained"]:
        step = d["steps"][0]
        print(f"  ...  {step['says']}")
        check("it names the scheme, not just the answer",
              bool(step["axis"]) and step["chose"] != step["needed"], step)
        check("and says both what they chose and what was needed",
              step["chose"].lower() in step["says"].lower()
              and step["needed"].lower() in step["says"].lower(), step["says"])

    # --- and it stays quiet when it should -----------------------------------
    right = diagnose.diagnose(SCOPE, q["quest_id"], q["answer"])
    check("the correct answer is not diagnosed as a mistake",
          not right["explained"], right)

    made_up = diagnose.diagnose(SCOPE, q["quest_id"], "something nobody offered")
    check("an option that was never offered is not invented a reason",
          not made_up["explained"], made_up)

    unknown = diagnose.diagnose(SCOPE, "no-such-quest", wrong_option)
    check("an unknown question produces silence rather than a guess",
          not unknown["explained"], unknown)

    # --- the pattern, which is the part a human tutor cannot do ---------------
    member = "reasoning-test-member"
    store.table(config.T_QUEST_RUNS).delete(f"member_id = '{member}'")
    thin = diagnose.pattern(SCOPE, member)
    check("no pattern is claimed from no attempts", thin["pattern"] is None, thin)

    # Four wrong answers, all on the same scheme.
    same_axis = None
    for cand in quests:
        labs = store.labels_for(SCOPE, cand["quest_id"])
        if labs:
            same_axis = labs[0]["axis"]
            break
    fed = 0
    for cand in quests:
        labs = store.labels_for(SCOPE, cand["quest_id"])
        if not labs or labs[0]["axis"] != same_axis:
            continue
        wrong = json.loads(cand["distractors"] or "[]")
        if not wrong:
            continue
        store.record_attempt({
            "run_id": f"rt-{fed}", "quest_id": cand["quest_id"], "scope": SCOPE,
            "member_id": member, "chosen": wrong[0], "correct": False,
            "seconds": 8.0, "helped": False, "answered_at": store.now()})
        fed += 1
        if fed >= 4:
            break

    p = diagnose.pattern(SCOPE, member)
    check("a repeated mistake on one scheme is named as a pattern",
          p["pattern"] == same_axis, p)
    if p["pattern"]:
        print(f"  ...  {p['says']}")
        check("with the numbers behind it, not just an assertion",
              p["hits"] >= 3 and 0 < p["share"] <= 1, p)

    store.table(config.T_QUEST_RUNS).delete(f"member_id = '{member}'")
    check("test attempts removed", not store.quest_attempts(SCOPE, member))

    # --- and it reads like English ------------------------------------------
    # A guide names its schemes in the plural, and a sentence about one option
    # needs the singular. "a managerial control categorie" undoes in one word
    # the impression that any of this was built carefully.
    from app.diagnose import _singular  # noqa: PLC0415
    wrong_english = [a["name"] for a in axes
                     if _singular(a["name"]).endswith(("ie", "sse", "si"))]
    check("scheme names are made singular properly", not wrong_english, wrong_english)

    print(f"\n{ok} passed, {bad} failed\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
