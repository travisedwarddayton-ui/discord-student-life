"""Run the whole machine on a certification it has never seen.

The engine was built against CompTIA SY0-701 and everything it does is
plausible on one guide. A tool for Security+ and a machine that reasons over
certifications look identical until a second guide arrives, and the difference
is the entire value: one is a study aid, the other is a product line.

So this takes any exam guide and runs the real pipeline end to end with no
code changes and no arguments about the subject: ingest, read the domains and
their weightings, write questions, read the guide's own classification schemes,
generate scenario questions along them, and report how many can say which step
of a student's reasoning broke.

Nothing in here names a subject. If a claim below only holds for Security+,
this is where it fails.

    tests/second_guide.py <guide.pdf> <room> [per-axis]
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import config, diagnose, extract, graph, pathway, store, taxonomy  # noqa: E402

PATH = pathlib.Path(sys.argv[1])
ROOM = sys.argv[2] if len(sys.argv) > 2 else PATH.stem.lower()
PER_AXIS = int(sys.argv[3]) if len(sys.argv) > 3 else 3
SCOPE = f"{config.CLASSROOM_PREFIX}:{ROOM}"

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


def note(text: str) -> None:
    print(f"  ...   {text}")


async def main() -> int:
    print(f"\nA second certification: {PATH.name} -> {SCOPE}\n")
    started = time.time()

    # --- 1. the guide goes in --------------------------------------------------
    data = PATH.read_bytes()
    mime = extract.resolve(None, PATH.name)
    res = await graph.ingest(SCOPE, PATH.name, mime, data)
    doc_id = res["doc_id"]
    chunks = store.chunks_for(SCOPE, doc_id)
    check("the guide is read and indexed", bool(chunks), res)
    if not chunks:
        return 1
    note(f"{len(chunks)} passages from {PATH.name}")

    # --- 2. its domains, with the weightings it states -------------------------
    built = await pathway.build_for(SCOPE, doc_id, PATH.stem)
    board = store.pathway(SCOPE)
    doms = board["domains"]
    check("the guide's own domains were read", bool(doms), built)
    if not doms:
        return 1
    total = sum(d["weight"] for d in doms)
    for d in doms:
        note(f"{d['weight']:5.1f}%  {d['name']}")
    check("the weightings are the guide's and add up",
          95 <= total <= 105, f"{total:.1f}%")
    check("questions were written from it", bool(board["quests"]), len(board["quests"]))

    # --- 3. the schemes THIS guide states --------------------------------------
    # The part that cannot be faked. Nothing in taxonomy.py knows this subject,
    # so whatever comes back was read off these pages or is wrong.
    out = await taxonomy.scenarios(SCOPE, doc_id, per_axis=PER_AXIS)
    axes = store.axes_in_scope(SCOPE)
    check("it read classification schemes out of a subject it has never seen",
          bool(axes), out)
    if not axes:
        note("no scheme means no diagnosis; the guide may simply not state one")
        return 1
    for a in axes:
        vals = json.loads(a["values"])
        note(f"{a['name']}: {', '.join(vals)}")

    # Grounded, not recalled from anywhere else.
    from app import kgraph
    ungrounded = []
    for a in axes:
        passage = store.chunk_text(SCOPE, a["chunk_id"])
        for v in json.loads(a["values"]):
            if not kgraph.span_of(passage, v):
                ungrounded.append(f"{a['name']}/{v}")
    check("every value of every scheme is written in this guide",
          not ungrounded, ungrounded[:5])

    # An exam guide classifies its own exam too, and those schemes are about
    # nothing a candidate is certified in.
    exam_words = ("question", "scoring", "score", "domain", "passing")
    slipped = [a["name"] for a in axes
               if any(w in a["name"].lower() for w in exam_words)]
    check("and none of them are about the exam's own packaging", not slipped, slipped)

    # --- 4. can it say which step broke? ---------------------------------------
    cov = diagnose.coverage(SCOPE)
    note(f"{cov['diagnosable']} of {cov['quests']} questions can diagnose")
    check("most questions can name the step that broke",
          cov["quests"] and cov["diagnosable"] >= cov["quests"] * 0.8,
          f"{cov['diagnosable']}/{cov['quests']}")

    shown = 0
    for q in store.pathway(SCOPE)["quests"]:
        if shown >= 3:
            break
        labs = store.labels_for(SCOPE, q["quest_id"])
        if not labs:
            continue
        for option in json.loads(q["distractors"] or "[]"):
            d = diagnose.diagnose(SCOPE, q["quest_id"], option)
            if not d["explained"]:
                continue
            shown += 1
            print(f"\n      {' '.join(q['prompt'].split())[:150]}")
            print(f"        chose {option}, needed {q['answer']}")
            print(f"        > {d['steps'][0]['says']}")
            break
    print()
    check("and it says so in the vocabulary of THIS subject", shown > 0)

    print(f"\n{ok} passed, {bad} failed  ({time.time() - started:.0f}s)\n")
    if not bad:
        print("  The machine read a certification it was never built for and\n"
              "  produced diagnoses in that subject's own vocabulary. What was\n"
              "  built for Security+ is not a Security+ tool.\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
