"""Does the estimator compute what it says it computes?

This is a test of arithmetic, not evidence about the product. The rows below
are fixtures chosen to make each rule visible; they are not students and they
say nothing whatever about whether naming a broken step helps anyone. That
question is answered only by real attempts, and until there are enough of them
`impact()` is required to say so rather than produce a number.

The rules being checked are the ones that would quietly corrupt a real result:

  * the outcome is the NEXT question on the scheme, not the same one again
  * a student counts once per scheme, not once per attempt
  * arms are assigned per student per scheme, and stay put
  * too little data reports as too little data, never as an effect of zero

    tests/impact_estimator.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, experiment, store  # noqa: E402

SCOPE = "classroom:__estimator_fixture__"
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


def wipe() -> None:
    for name in (config.T_QUEST_RUNS, config.T_LABELS):
        try:
            store.table(name).delete(f"scope = '{SCOPE}'")
        except Exception:
            pass


def label(quest_id: str, axis: str) -> None:
    """Two options sitting on two values of one scheme is what makes a question
    diagnosable. `option` is the text a student clicks, which is what a
    diagnosis is looked up by; `value` is where that option sits on the scheme."""
    store.upsert_labels([
        {"label_id": store.stable_id(SCOPE, quest_id, option, axis), "scope": SCOPE,
         "quest_id": quest_id, "option": option, "role": role, "axis": axis,
         "value": value, "chunk_id": "c1", "created_at": store.now()}
        for option, role, value in (("Preventive", "answer", "Preventive"),
                                    ("Detective", "distractor", "Detective"))])


def attempt(member: str, quest_id: str, correct: bool, at: str) -> None:
    store.record_attempt({
        "run_id": f"{member}-{quest_id}-{at}", "quest_id": quest_id, "scope": SCOPE,
        "member_id": member, "chosen": "Preventive" if correct else "Detective",
        "correct": correct,
        "seconds": 5.0, "helped": False, "answered_at": at})


def main() -> int:
    print("\nThe impact estimator (fixtures, not students)\n")
    wipe()
    for q, axis in (("q1", "control types"), ("q2", "control types"),
                    ("q3", "encryption level")):
        label(q, axis)

    # m1: wrong on q1, then RIGHT on q2 — one outcome, correct.
    attempt("m1", "q1", False, "2026-08-26T10:00:00Z")
    attempt("m1", "q2", True, "2026-08-26T10:01:00Z")
    # m2: wrong on q1, then the SAME question again, then wrong on q2.
    # The retry must be ignored and the outcome taken from q2.
    attempt("m2", "q1", False, "2026-08-26T10:00:00Z")
    attempt("m2", "q1", True, "2026-08-26T10:00:30Z")
    attempt("m2", "q2", False, "2026-08-26T10:01:00Z")
    # m3: wrong on q1 and nothing after — no outcome yet, not a failure.
    attempt("m3", "q1", False, "2026-08-26T10:00:00Z")
    # m4: right first time — never confused, so never treated.
    attempt("m4", "q1", True, "2026-08-26T10:00:00Z")
    attempt("m4", "q2", True, "2026-08-26T10:01:00Z")

    rows = experiment.outcomes(SCOPE)
    by_member = {r["member_id"]: r for r in rows}

    check("a student who was confused and met another question counts once",
          len(rows) == 2 and set(by_member) == {"m1", "m2"}, rows)
    check("the outcome is the next question, not the same one retried",
          by_member.get("m2", {}).get("on") == "q2", by_member.get("m2"))
    check("answering the same question again is not counted as learning",
          by_member.get("m2", {}).get("correct") is False, by_member.get("m2"))
    check("a student still on their first wrong answer has no outcome yet",
          "m3" not in by_member)
    check("a student who was never wrong is never treated", "m4" not in by_member)

    # Arms: stable, and per scheme rather than per student.
    a1 = experiment.arm("m1", SCOPE, "control types")
    check("the arm is stable for one student on one scheme",
          all(experiment.arm("m1", SCOPE, "control types") == a1 for _ in range(5)))
    check("and is decided per scheme, not once per student",
          {experiment.arm(f"m{i}", SCOPE, "control types") for i in range(40)} ==
          {"told", "withheld"})
    both = {experiment.arm("m1", SCOPE, ax)
            for ax in ("control types", "encryption level", "certificate type",
                       "threat actors", "backup type", "data classification")}
    check("one student can be in different arms on different schemes",
          len(both) == 2, both)

    # Withholding actually withholds. q1 sits on "control types", so find a
    # student the hash put in each arm for that scheme and check both: the
    # withheld one must see nothing, and the told one must see the step, or
    # the experiment is measuring the difference between nothing and nothing.
    told_member = next(m for m in (f"s{i}" for i in range(200))
                       if experiment.arm(m, SCOPE, "control types") == "told")
    held_member = next(m for m in (f"s{i}" for i in range(200))
                       if experiment.arm(m, SCOPE, "control types") == "withheld")
    check("a withheld student is shown no step at all",
          experiment.steps_to_show(SCOPE, held_member, "q1", "Detective") == [])
    check("and a told student is shown one, so the arms actually differ",
          bool(experiment.steps_to_show(SCOPE, told_member, "q1", "Detective")))

    # The number, or the refusal to give one.
    out = experiment.impact(SCOPE)
    check("too little data is reported as too little data, not as no effect",
          not out["known"] and "not enough" in out["says"], out["says"])
    check("and the counts are still shown so the gap is visible",
          out["arms"]["told"]["n"] + out["arms"]["withheld"]["n"] == len(rows), out)
    print(f"  ...   {out['says']}")

    # The interval, on numbers where it is known by hand.
    lo, hi = experiment._wilson(5, 10)
    check("the interval brackets the estimate and stays inside 0..1",
          lo < 0.5 < hi and 0 <= lo and hi <= 1, (lo, hi))
    check("an interval on zero successes does not go below zero",
          experiment._wilson(0, 10)[0] >= 0)

    wipe()
    check("fixtures removed", not store.quest_attempts(SCOPE))
    print(f"\n{ok} passed, {bad} failed\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
