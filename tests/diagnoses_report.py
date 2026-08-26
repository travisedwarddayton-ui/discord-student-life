"""The artifact to put in front of a Security+ instructor.

The claim this product rests on is not "the answers are good". It is that when
a student gets something wrong, the system can say **which step of their
reasoning broke** — and that the step it names is the mistake real students
actually make.

That claim is cheap to test and expensive to assume, so this prints it: real
questions from the guide, a real wrong option, and the diagnosis the engine
produces, with the passage it was read out of. One question to ask an
instructor about each:

    Is that the mistake your students actually make?

If the answer is no, the premise is wrong and no amount of building fixes it.

    tests/diagnoses_report.py [scope] [n]
"""
from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import diagnose, store  # noqa: E402

SCOPE = sys.argv[1] if len(sys.argv) > 1 else "classroom:secplus"
WANT = int(sys.argv[2]) if len(sys.argv) > 2 else 10
WIDTH = 78


def wrap(text: str, first: str = "      ", rest: str | None = None) -> str:
    """Prefix the first line only. Repeating "Q:" down the left margin made a
    question look like three questions."""
    return textwrap.fill(" ".join(text.split()), WIDTH,
                         initial_indent=first,
                         subsequent_indent=rest if rest is not None else " " * len(first))


def main() -> int:
    cov = diagnose.coverage(SCOPE)
    board = store.pathway(SCOPE)
    objectives = {o["objective_id"]: o for o in board["objectives"]}

    # Read, not hardcoded. This said "the CompTIA SY0-701 objectives" on every
    # report including the AWS one, which is the same overfitting the engine
    # itself was just cleared of.
    sources = [d.get("filename") or "" for d in store.list_documents(SCOPE)]
    source = ", ".join(s for s in sources if s) or SCOPE

    print("=" * WIDTH)
    print("  WHICH STEP BROKE".center(WIDTH))
    print(f"  diagnoses produced from {source}".center(WIDTH))
    print("=" * WIDTH)
    print(f"\n  Schemes read out of the guide : {', '.join(cov['axes']) or 'none'}")
    print(f"  Questions on the board        : {cov['quests']}")
    print(f"  Labelled against a scheme     : {cov['labelled']}")
    print(f"  Able to produce a diagnosis   : {cov['diagnosable']}")
    print("\n  A question is only diagnosable when its options sit on different")
    print("  values of a scheme. One where every option is the same kind can be")
    print("  marked right or wrong and cannot say why.\n")

    shown = 0
    for q in board["quests"]:
        if shown >= WANT:
            break
        labels = store.labels_for(SCOPE, q["quest_id"])
        if not labels:
            continue
        wrong = json.loads(q["distractors"] or "[]")
        for option in wrong:
            d = diagnose.diagnose(SCOPE, q["quest_id"], option)
            if not d["explained"]:
                continue
            shown += 1
            o = objectives.get(q["objective_id"])
            axis = labels[0]["axis"] if labels else ""
            where = (f"{o['domain']}  ·  {o['domain_weight']:.0f}% of the exam"
                     if o else "from the guide's own scheme")
            print("-" * WIDTH)
            print(f"  {shown}.  scheme: {axis}   ({where})")
            print(wrap(q["prompt"], "      Q:  "))
            print(f"\n      They chose : {option}")
            print(f"      Correct    : {q['answer']}")
            print("\n      DIAGNOSIS")
            for step in d["steps"]:
                print(wrap(step["says"], "        >  "))
            passage = store.chunk_text(SCOPE, q["chunk_id"])
            span = passage[max(0, q["span_start"] - 60):q["span_end"] + 60]
            print("\n      From the guide:")
            print(wrap("…" + " ".join(span.split()) + "…", "        "))
            print()
            break

    if not shown:
        print("  No diagnosable question yet. Either the chain has not been\n"
              "  labelled, or every option on every question sits on the same\n"
              "  value, which is worth knowing before claiming otherwise.\n")
        return 1

    print("=" * WIDTH)
    print("\n  Ask a Security+ instructor one question about each of these:\n")
    print("      Is that the mistake your students actually make?\n")
    print("  Yes means the premise holds and the engine is worth building out.")
    print("  No means Security+ failures are recall rather than reasoning, and")
    print("  the whole approach needs rethinking before another day goes into it.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
