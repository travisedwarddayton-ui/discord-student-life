"""Does the subject gate still keep the subject and drop the exam?

A guide classifies its own exam as readily as it classifies the subject, and
"types of questions: multiple-choice, performance-based" is a real
classification scheme about nothing a candidate is certified in. Generating
questions along it would produce a study tool that tests knowledge of the
answer sheet.

This exists because the gate was silently broken and nothing caught it. It
answered false for every scheme this guide states, including security controls
and control types, and the failure was invisible: the axes had already been
stored by an earlier run, so the board still worked. The next guide ingested
would have produced "states no classification scheme to reason over" and looked
like a property of the guide.

A prompt is not code and drifts when the model behind it changes, so the cases
that decided the wording are kept where a regression shows up as a failure
rather than as an empty board.

    tests/gate_subject.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import llm, taxonomy  # noqa: E402

# Left column: what the guide calls it and the values it lists. Right: whether
# a candidate is examined on it. The first five are read out of SY0-701; the
# last three are the shapes that fooled three successive regexes.
CASES = [
    ("security controls",
     "Technical, Managerial, Operational, Physical", True),
    ("control types",
     "Preventive, Deterrent, Detective, Corrective, Compensating, Directive", True),
    ("encryption level",
     "Full-disk, Partition, File, Volume, Database, Record", True),
    ("certificate type",
     "Self-signed, Third-party, Wildcard", True),
    ("threat actors",
     "Nation-state, Unskilled attacker, Hacktivist, Insider threat, "
     "Organized crime, Shadow IT", True),
    ("types of questions",
     "Multiple-choice, performance-based", False),
    ("exam domains",
     "General Security Concepts, Threats, Security Architecture", False),
    ("scoring", "Scaled score, Pass, Fail", False),
]

# One wrong call out of eight is a study tool with one useless scheme in it, or
# one real scheme missing. Both are survivable; a gate that has stopped
# discriminating at all is not.
FLOOR = 7


async def main() -> int:
    print("\nThe subject gate\n")
    good = 0
    for scheme, values, want in CASES:
        got = await llm.yes_no(taxonomy.SUBJECT_AXIS % (scheme, values), "subject")
        ok = got == want
        good += ok
        kind = "the subject" if want else "the exam itself"
        print(f"  {'PASS' if ok else 'FAIL'}  {scheme:20s} is {kind}"
              f"{'' if ok else f'  — called it {"subject" if got else "exam"}'}")

    print(f"\n{good} of {len(CASES)} correct, floor {FLOOR}\n")
    if good < FLOOR:
        print("  The gate has stopped discriminating. Left alone this does not\n"
              "  raise an error: it produces a guide that appears to state no\n"
              "  classification scheme, and an empty board that looks like the\n"
              "  guide's fault.\n")
    return 0 if good >= FLOOR else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
