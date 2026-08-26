#!/usr/bin/env python3
"""What difference does naming the broken step actually make?

Reads the live attempts and reports the comparison, or says plainly that there
is not enough to report. Half the confusions have the diagnosis withheld, per
student per scheme, so this is a comparison between arms within the same
students rather than between whoever happened to turn up.

    ops/measure_impact.py [room]
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import config, experiment  # noqa: E402

ROOM = sys.argv[1] if len(sys.argv) > 1 else "secplus"
SCOPE = f"{config.CLASSROOM_PREFIX}:{ROOM}"
WIDTH = 74


def main() -> int:
    out = experiment.impact(SCOPE)
    told, held = out["arms"]["told"], out["arms"]["withheld"]

    print("=" * WIDTH)
    print("  DOES NAMING THE STEP HELP".center(WIDTH))
    print(f"  {SCOPE}".center(WIDTH))
    print("=" * WIDTH)
    print("\n  Measured on the next question a student meets on the SAME scheme")
    print("  after getting one wrong on it. Not the same question again, which")
    print("  measures memory of an answer rather than a repaired idea.\n")
    print(f"  {'':10s} {'students':>9s} {'outcomes':>9s} {'next one right':>15s}"
          f" {'95% interval':>16s}")
    for name, a in (("told", told), ("withheld", held)):
        span = (f"{a['lo']:.0%} to {a['hi']:.0%}" if a["n"] else "—")
        rate = f"{a['correct']}/{a['n']} = {a['rate']:.0%}" if a["n"] else "—"
        print(f"  {name:10s} {a['students']:9d} {a['n']:9d} {rate:>15s} {span:>16s}")

    print()
    if out["known"]:
        print(f"  {out['says']}")
        if not out["separated"]:
            print("\n  The intervals overlap. Keep collecting before acting on it.")
    else:
        print(f"  {out['says']}.")
        print("\n  This is the honest state of the question, not a null result.")
        print("  The instrument is live and recording; it needs students.")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
