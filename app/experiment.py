"""Does being told which step broke actually help, or does it just read well?

Everything else in this codebase measures whether the engine does what it
claims: the schemes are grounded, the diagnoses are true of the questions, the
machine generalises to a second certification. None of that is evidence that a
student learns more. A sentence can be correct, well-grounded, and make no
difference to anybody, and a study tool that cannot tell those apart will
happily be built for years.

So the diagnosis is withheld from half the confusions, and the two halves are
compared.

**The unit of assignment is the student and the scheme, not the question.**
Randomising per question would contaminate immediately: a student told "you
chose a detective control where this needs a compensating one" carries that
into the very next control-types question, which is supposed to be the
untreated one. Randomising per (member, scheme) means a student is either told
or not told about control types throughout, while still being told about
encryption levels half the time, so the comparison is between arms *within* a
student and does not depend on which students turn up.

**The outcome is the next question on that same scheme.** Not the same
question, which measures memory of an answer, and not overall accuracy, which
is mostly a fact about who is playing. If naming the broken step teaches
anything, it shows up as getting a DIFFERENT situation on that scheme right.

**Nobody is worse off than a normal study tool.** Both arms get marked, get the
correct answer, and get the passage from the guide that settles it. The
withheld arm gets exactly what every other certification tool gives. The told
arm gets one extra sentence.

Assignment is a hash rather than a stored coin flip: reproducible, needs no
schema, and cannot drift out of step with the data it explains.
"""
from __future__ import annotations

import hashlib
import os

from . import diagnose, store

# Off means everyone is told, which is the product as designed. On means half
# the confusions are held back so the difference can be measured. It is a
# measurement, so it should be switched off once it has an answer.
RUNNING = os.environ.get("ACC_EXPERIMENT", "1") not in ("0", "false", "no")

# Below this many students in the smaller arm, there is no number worth
# reporting. Said out loud rather than left to a reader to notice: the failure
# mode of a small experiment is not a wrong answer, it is a confident one.
MIN_PER_ARM = 12


def arm(member_id: str, scope: str, axis: str) -> str:
    """"told" or "withheld", stable for this student on this scheme."""
    if not RUNNING:
        return "told"
    key = f"{scope}|{member_id}|{axis}".encode()
    return "told" if hashlib.sha256(key).digest()[0] % 2 == 0 else "withheld"


def steps_to_show(scope: str, member_id: str, quest_id: str, chosen: str) -> list[dict]:
    """The diagnosis this student should see, which may be none of it.

    Filtered per scheme rather than all-or-nothing, because a question can sit
    on two schemes and the arms are per scheme.
    """
    found = diagnose.diagnose(scope, quest_id, chosen)
    if not found["explained"]:
        return []
    return [s for s in found["steps"]
            if arm(member_id, scope, s["axis"]) == "told"]


# --- reading the result ------------------------------------------------------

def _axes_of(scope: str, quest_id: str, cache: dict) -> set[str]:
    if quest_id not in cache:
        cache[quest_id] = {lab["axis"] for lab in store.labels_for(scope, quest_id)}
    return cache[quest_id]


def outcomes(scope: str) -> list[dict]:
    """One row per (student, scheme) that reached a second question.

    A row exists only where the student got one wrong on a scheme and then met
    a DIFFERENT question on that same scheme afterwards. Everything else is a
    student who has not yet been asked the question this measures.
    """
    attempts = sorted(store.quest_attempts(scope),
                      key=lambda a: (a["member_id"], a["answered_at"]))
    cache: dict[str, set[str]] = {}
    by_member: dict[str, list] = {}
    for a in attempts:
        by_member.setdefault(a["member_id"], []).append(a)

    rows = []
    for member, theirs in by_member.items():
        # first wrong answer per scheme, then the next question on that scheme
        confused_at: dict[str, dict] = {}
        for a in theirs:
            for axis in _axes_of(scope, a["quest_id"], cache):
                if axis in confused_at:
                    prior = confused_at[axis]
                    if a["quest_id"] == prior["quest_id"]:
                        continue          # same question again is memory, not learning
                    if prior.get("done"):
                        continue          # one outcome per student per scheme
                    prior["done"] = True
                    rows.append({
                        "member_id": member, "axis": axis,
                        "arm": arm(member, scope, axis),
                        "correct": bool(a["correct"]),
                        "after": prior["quest_id"], "on": a["quest_id"],
                    })
                elif not a["correct"]:
                    confused_at[axis] = {"quest_id": a["quest_id"], "done": False}
    return rows


def _wilson(hits: int, n: int) -> tuple[float, float]:
    """95% interval for a proportion. Wilson rather than the textbook normal
    one, which produces intervals reaching past 100% on the small counts this
    will have for a long time."""
    if not n:
        return (0.0, 0.0)
    z = 1.96
    p = hits / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, centre - half), min(1.0, centre + half))


def impact(scope: str) -> dict:
    """The effect of naming the step, or an honest statement that it is unknown."""
    rows = outcomes(scope)
    arms = {"told": [r for r in rows if r["arm"] == "told"],
            "withheld": [r for r in rows if r["arm"] == "withheld"]}
    out = {"rows": len(rows), "arms": {}, "known": False, "says": ""}
    for name, group in arms.items():
        hits = sum(r["correct"] for r in group)
        n = len(group)
        lo, hi = _wilson(hits, n)
        out["arms"][name] = {"n": n, "correct": hits,
                             "rate": hits / n if n else 0.0, "lo": lo, "hi": hi,
                             "students": len({r["member_id"] for r in group})}

    small = min(out["arms"]["told"]["n"], out["arms"]["withheld"]["n"])
    if small < MIN_PER_ARM:
        out["says"] = (f"not enough yet: {small} in the smaller arm, "
                       f"{MIN_PER_ARM} needed before this means anything")
        return out

    told, held = out["arms"]["told"], out["arms"]["withheld"]
    out["known"] = True
    out["difference"] = told["rate"] - held["rate"]
    # Overlapping intervals is the honest way to say "we cannot tell yet"
    # without pretending a p-value settles it on counts this size.
    out["separated"] = told["lo"] > held["hi"] or held["lo"] > told["hi"]
    direction = "better" if out["difference"] > 0 else "worse"
    out["says"] = (
        f"students told which step broke get the next question on that scheme "
        f"right {told['rate']:.0%} of the time ({told['correct']}/{told['n']}), "
        f"against {held['rate']:.0%} ({held['correct']}/{held['n']}) when only "
        f"the answer is shown: {abs(out['difference']):.0%} {direction}"
        + ("" if out["separated"] else
           ", though the intervals still overlap and this could yet be noise"))
    return out
