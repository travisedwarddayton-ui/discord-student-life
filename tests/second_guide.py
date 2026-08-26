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

Pass --fresh to purge the room first, so the run starts from nothing and the
result is a claim about the machine rather than about what a previous run left
lying around.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import config, diagnose, extract, graph, pathway, store, taxonomy  # noqa: E402

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
FRESH = "--fresh" in sys.argv
PATH = pathlib.Path(ARGS[0])
ROOM = ARGS[1] if len(ARGS) > 1 else PATH.stem.lower()
PER_AXIS = int(ARGS[2]) if len(ARGS) > 2 else 3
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


def purge(scope: str) -> None:
    """Empty one room. Named scopes only, and never a blank one, because the
    scope is the only thing separating this room's rows from every other
    room's in the same tables."""
    if not scope or scope == config.CLASSROOM_PREFIX:
        raise SystemExit(f"refusing to purge {scope!r}")
    where = f"scope = '{scope}'"
    for name in (config.T_OBJECTIVES, config.T_QUESTS, config.T_QUEST_RUNS,
                 config.T_AXES, config.T_LABELS):
        try:
            store.table(name).delete(where)
        except Exception as exc:            # a table that does not exist yet
            note(f"{name}: {exc}")
    for doc in store.list_documents(scope):
        store.delete_document(scope, doc["doc_id"])
    note(f"purged {scope}")


def domains_of(board: dict) -> list[dict]:
    """What /acc/api/board derives and store.pathway does not return: one entry
    per domain, carrying the weighting the guide states for it."""
    out: dict[str, dict] = {}
    for o in board["objectives"]:
        out.setdefault(o["domain"], {"name": o["domain"],
                                     "weight": float(o["domain_weight"] or 0)})
    return sorted(out.values(), key=lambda d: -d["weight"])


async def main() -> int:
    print(f"\nA second certification: {PATH.name} -> {SCOPE}\n")
    started = time.time()
    if FRESH:
        purge(SCOPE)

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
    doms = domains_of(board)
    check("the guide's own domains were read", bool(doms), built)
    if not doms:
        return 1
    total = sum(d["weight"] for d in doms)
    for d in doms:
        note(f"{d['weight']:5.1f}%  {d['name']}")
    # This is the check that catches a guide being read twice under two names.
    # AWS writes "Domain 1: Cloud Concepts" in its outline and "Cloud Concepts"
    # in its body; keying on the raw string stored both, and the board claimed
    # weightings totalling 200%.
    check("the weightings are the guide's and add up",
          95 <= total <= 105, f"{total:.1f}% across {len(doms)} domains")
    check("no domain was read twice under two spellings",
          len({d["name"].lower().lstrip("0123456789.: -") for d in doms}) == len(doms),
          [d["name"] for d in doms])
    check("questions were written from it", bool(board["quests"]), len(board["quests"]))

    # --- 3. the schemes THIS guide states --------------------------------------
    # The part that cannot be faked. Nothing in taxonomy.py knows this subject,
    # so whatever comes back was read off these pages or is wrong.
    #
    # Two steps, and they are not interchangeable: build_for READS the schemes
    # out of the guide and commits them, scenarios writes questions along the
    # schemes already committed. Calling only the second on a fresh room
    # reports "no scheme to reason over yet", which sounds like a guide that
    # states no schemes and is really a step that was never run.
    read_out = await taxonomy.build_for(SCOPE, doc_id)
    note(f"reading schemes: {read_out.get('detail') or read_out}")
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
    built = len(store.labelled_quests(SCOPE))
    note(f"{cov['diagnosable']} of {cov['quests']} questions on the board can diagnose")
    note(f"{cov['diagnosable']} of {built} built along a scheme can diagnose")
    # Two different claims, and only the second is the engine's. A question
    # generated ALONG a scheme must always be able to name the step, because
    # that is what it was constructed from; the board also carries recall
    # questions from the pathway stage, which mark right or wrong and cannot
    # say why. Checking the board share instead would make the engine look
    # worse or better depending on how many recall questions happened to
    # survive, which is a fact about the other stage.
    check("every question built along a scheme can name the step that broke",
          built and cov["diagnosable"] == built, f"{cov['diagnosable']}/{built}")
    if cov["quests"] > built:
        note(f"{cov['quests'] - built} recall questions on this board cannot "
             f"diagnose, by construction")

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
