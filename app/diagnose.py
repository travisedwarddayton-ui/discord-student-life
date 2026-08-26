"""What went wrong, said in terms of the student's reasoning.

No model runs here. Everything this needs was worked out once, offline, in
`taxonomy.py`, so a diagnosis is a comparison between two stored labels: what
the option the student chose is, and what the question needed. That buys three
things a live agent loop cannot:

  * it is instant, so it arrives while they still care
  * it is identical for everyone, which matters because students compare notes
    and two different explanations of the same mistake destroy trust in both
  * it can be shown its working, because the working is a row with a span

The distinction it draws is the point of the whole exercise. "Wrong, the answer
was X" tells a student nothing they could not read off the answer key.
"You chose a detective control where this scenario needs a preventive one" says
which link in their reasoning broke, and that is a different lesson from "you
picked the wrong box".

And across attempts it becomes the thing no human tutor holding two hundred
students could offer: not that they get things wrong, but that they keep
getting the *same step* wrong.
"""
from __future__ import annotations

from . import store

# Below this many attempts a pattern is a coincidence. Two wrong answers on the
# same axis is a bad afternoon; five is a habit worth naming.
PATTERN_MIN = 3
PATTERN_SHARE = 0.6


def diagnose(scope: str, quest_id: str, chosen: str) -> dict:
    """Why this option was wrong, on every scheme where it differs.

    Silent when it has nothing grounded to say. A diagnosis invented to fill
    the space is worse than "not this time", because a student will change how
    they reason to match it.
    """
    labels = store.labels_for(scope, quest_id)
    if not labels:
        return {"steps": [], "explained": False}

    want = {lab["axis"]: lab["value"] for lab in labels if lab["role"] == "answer"}
    norm = (chosen or "").strip().casefold()
    got = {lab["axis"]: lab["value"] for lab in labels
           if lab["option"].strip().casefold() == norm}
    if not got:
        return {"steps": [], "explained": False}

    steps = []
    for axis, wanted in want.items():
        theirs = got.get(axis)
        if theirs is None or theirs == wanted:
            continue
        steps.append({
            "axis": axis, "chose": theirs, "needed": wanted,
            "says": f"You chose {_article(theirs)} {theirs.lower()} "
                    f"{_singular(axis)} where the situation calls for "
                    f"{_article(wanted)} {wanted.lower()} one.",
        })
    return {"steps": steps, "explained": bool(steps)}


def _article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _singular(axis: str) -> str:
    """Guides name their schemes in the plural — "security controls", "control
    categories" — and a sentence about one option needs the singular.

    Chopping the trailing "s" is enough until the guide says "categories", and
    then a student is told they chose "a managerial control categorie", which
    undoes in one word the impression that anything here was built carefully.
    The words that need more than a chop are ordinary English, so they are
    handled as ordinary English rather than listed.
    """
    axis = axis.strip()
    head, _, last = axis.rpartition(" ")
    word = last or axis

    if word.endswith(("ss", "sis", "us")) or not word.endswith("s"):
        return axis                          # analysis, access, status, testing
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "y"               # categories -> category
    elif word.endswith(("ses", "xes", "zes", "ches", "shes")):
        word = word[:-2]                     # processes -> process
    else:
        word = word[:-1]                     # actors -> actor
    return f"{head} {word}".strip() if head else word


def pattern(scope: str, member_id: str) -> dict:
    """The thing worth knowing after twenty questions rather than one.

    Counts which scheme a member's wrong answers keep breaking on, and names it
    only when it is lopsided enough to be a habit. Reported with the numbers
    behind it, because "you keep confusing control types" is a claim a student
    is entitled to check.
    """
    attempts = [a for a in store.quest_attempts(scope, member_id) if not a["correct"]]
    if len(attempts) < PATTERN_MIN:
        return {"pattern": None, "wrong": len(attempts),
                "detail": f"{len(attempts)} wrong so far; a pattern needs at least "
                          f"{PATTERN_MIN}"}

    counts: dict[str, int] = {}
    detail: dict[str, dict[str, int]] = {}
    diagnosed = 0
    for a in attempts:
        d = diagnose(scope, a["quest_id"], a["chosen"])
        if not d["explained"]:
            continue
        diagnosed += 1
        for step in d["steps"]:
            counts[step["axis"]] = counts.get(step["axis"], 0) + 1
            pair = detail.setdefault(step["axis"], {})
            key = f"{step['chose']} instead of {step['needed']}"
            pair[key] = pair.get(key, 0) + 1

    if not counts or not diagnosed:
        return {"pattern": None, "wrong": len(attempts),
                "detail": "none of the wrong answers could be placed on a scheme"}

    axis, hits = max(counts.items(), key=lambda kv: kv[1])
    share = hits / diagnosed
    if share < PATTERN_SHARE:
        return {"pattern": None, "wrong": len(attempts), "diagnosed": diagnosed,
                "detail": "the mistakes are spread across schemes rather than "
                          "concentrated on one"}

    worst = max(detail[axis].items(), key=lambda kv: kv[1])
    return {
        "pattern": axis, "wrong": len(attempts), "diagnosed": diagnosed,
        "hits": hits, "share": round(share, 2),
        "commonest": worst[0], "commonest_count": worst[1],
        "says": f"{hits} of your {diagnosed} explained mistakes are on {axis}, "
                f"most often {worst[0].lower()}.",
        "detail": detail[axis],
    }


def coverage(scope: str) -> dict:
    """How much of the board can actually diagnose, stated rather than implied.

    A question with no labels still marks right or wrong; it just cannot say
    why. Knowing the split is the difference between a claim and a measurement.
    """
    board = store.pathway(scope)
    labelled = store.labelled_quests(scope)
    quests = board["quests"]
    useful = 0
    for q in quests:
        labs = store.labels_for(scope, q["quest_id"])
        by_axis: dict[str, set] = {}
        for lab in labs:
            by_axis.setdefault(lab["axis"], set()).add(lab["value"])
        if any(len(v) > 1 for v in by_axis.values()):
            useful += 1
    return {
        "quests": len(quests),
        "labelled": len([q for q in quests if q["quest_id"] in labelled]),
        "diagnosable": useful,
        "axes": [a["name"] for a in store.axes_in_scope(scope)],
    }
