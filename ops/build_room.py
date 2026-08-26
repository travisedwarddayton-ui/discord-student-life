#!/usr/bin/env python3
"""Build a certification room until it stops growing, and say what it reaches.

The pathway and the taxonomy both take a bite per run and resume, which is
right for a background job and useless as a way of asking "is this exam
covered". This drives them to convergence and then measures the only number
that answers that question honestly.

REACH is the share of the exam's SCORED CONTENT that has at least one question
able to say which step of a student's reasoning broke. It is weighted by the
guide's own domain weightings, and within a domain by the fraction of its
objectives that are covered, so a domain worth 28% with a third of its
objectives covered contributes 9.3 and not 28. A student cannot revise what the
board cannot ask about, so unreached content is the honest measure of what this
does not yet do.

    ops/build_room.py <guide.pdf> <room> [--fresh] [--rounds N]
    ops/build_room.py --report <room>          measure without building

Idempotent without --fresh: re-running adds what is missing and leaves the rest.
"""
from __future__ import annotations

import asyncio
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import config, diagnose, extract, graph, pathway, store, taxonomy  # noqa: E402

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
FRESH = "--fresh" in sys.argv
ROUNDS = 12
for i, a in enumerate(sys.argv):
    if a == "--rounds" and i + 1 < len(sys.argv):
        ROUNDS = int(sys.argv[i + 1])

REPORT_ONLY = "--report" in sys.argv
if REPORT_ONLY:
    PATH = None
    ROOM = ARGS[0]
else:
    PATH = pathlib.Path(ARGS[0])
    ROOM = ARGS[1] if len(ARGS) > 1 else PATH.stem.lower()
SCOPE = f"{config.CLASSROOM_PREFIX}:{ROOM}"


def purge(scope: str) -> None:
    if not scope or scope == config.CLASSROOM_PREFIX:
        raise SystemExit(f"refusing to purge {scope!r}")
    for name in (config.T_OBJECTIVES, config.T_QUESTS, config.T_QUEST_RUNS,
                 config.T_AXES, config.T_LABELS):
        try:
            store.table(name).delete(f"scope = '{scope}'")
        except Exception:
            pass
    for doc in store.list_documents(scope):
        store.delete_document(scope, doc["doc_id"])
    print(f"  purged {scope}")


def reach(scope: str) -> dict:
    """Share of scored content with at least one diagnosable question.

    Weighted twice: by what the guide says each domain is worth, and within a
    domain by how many of its objectives are actually covered. Reporting only
    the first would let one question in a 28% domain claim the whole 28%.
    """
    board = store.pathway(scope)
    labelled = store.labelled_quests(scope)
    objectives = board["objectives"]
    if not objectives:
        return {"reach": 0.0, "domains": [], "objectives": 0, "covered": 0}

    diagnosable = set()
    for q in board["quests"]:
        if q["quest_id"] not in labelled:
            continue
        labs = store.labels_for(scope, q["quest_id"])
        by_axis: dict[str, set] = {}
        for lab in labs:
            by_axis.setdefault(lab["axis"], set()).add(lab["value"])
        if any(len(v) > 1 for v in by_axis.values()):
            diagnosable.add(q["objective_id"])

    doms: dict[str, dict] = {}
    for o in objectives:
        d = doms.setdefault(o["domain"], {
            "domain": o["domain"], "weight": float(o["domain_weight"] or 0),
            "objectives": 0, "covered": 0})
        d["objectives"] += 1
        d["covered"] += o["objective_id"] in diagnosable

    total = 0.0
    for d in doms.values():
        d["share"] = d["covered"] / d["objectives"] if d["objectives"] else 0.0
        d["earned"] = d["weight"] * d["share"]
        total += d["earned"]
    return {
        "reach": total,
        "domains": sorted(doms.values(), key=lambda d: -d["weight"]),
        "objectives": len(objectives),
        "covered": sum(d["covered"] for d in doms.values()),
    }


def report(scope: str) -> float:
    r = reach(scope)
    cov = diagnose.coverage(scope)
    print(f"\n  {'domain':46s} {'worth':>6s} {'objectives':>11s} {'earned':>7s}")
    for d in r["domains"]:
        print(f"  {d['domain'][:46]:46s} {d['weight']:5.0f}% "
              f"{d['covered']:5d}/{d['objectives']:<5d} {d['earned']:6.1f}%")
    print(f"  {'':46s} {'':6s} {r['covered']:5d}/{r['objectives']:<5d} "
          f"{r['reach']:6.1f}%")
    print(f"\n  REACH {r['reach']:.0f}% of scored content  ·  "
          f"{len(cov['axes'])} schemes  ·  {cov['diagnosable']} diagnosable "
          f"of {cov['quests']} questions\n")
    return r["reach"]


async def main() -> int:
    started = time.time()
    if REPORT_ONLY:
        print(f"\n{SCOPE}")
        report(SCOPE)
        return 0
    print(f"\nBuilding {SCOPE} from {PATH.name}\n")
    if FRESH:
        purge(SCOPE)

    data = PATH.read_bytes()
    res = await graph.ingest(SCOPE, PATH.name, extract.resolve(None, PATH.name), data)
    doc_id = res["doc_id"]
    print(f"  {len(store.chunks_for(SCOPE, doc_id))} passages")

    # --- objectives and questions, until a round adds nothing ------------------
    last = (-1, -1)
    for i in range(ROUNDS):
        await pathway.build_for(SCOPE, doc_id, PATH.stem)
        b = store.pathway(SCOPE)
        now = (len(b["objectives"]), len(b["quests"]))
        print(f"  pathway round {i + 1}: {now[0]} objectives, {now[1]} questions")
        if now == last:
            break
        last = now

    # --- the guide's schemes ---------------------------------------------------
    out = await taxonomy.build_for(SCOPE, doc_id)
    axes = store.axes_in_scope(SCOPE)
    print(f"  schemes: {len(axes)}  ({out.get('detail', '')})")
    for a in axes:
        print(f"    - {a['name']}")

    # --- questions built along them, until a round adds nothing ----------------
    last_q = -1
    for i in range(ROUNDS):
        written = await taxonomy.scenarios(SCOPE, doc_id, per_axis=3)
        total = len(store.labelled_quests(SCOPE))
        print(f"  scenario round {i + 1}: {total} scheme-built "
              f"({written.get('written', 0)} new)")
        if total == last_q:
            break
        last_q = total

    reached = report(SCOPE)
    print(f"  {time.time() - started:.0f}s\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
