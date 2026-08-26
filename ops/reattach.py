#!/usr/bin/env python3
"""Put scheme-built questions under the objective their scheme is stated in.

A question built along a classification scheme belongs to whichever objective
the guide states that scheme under. That was originally resolved by exact
passage, which is correct and often silent: a scheme landing one chunk after
its objective heading attached to nothing, and an objective with no attached
question counts as unreached however well the engine can actually teach it.

Attachment now walks back to the last objective at or before the scheme, which
is how these guides are laid out. This applies that rule to questions already
written, so the board does not have to be regenerated to benefit.

Arithmetic only, no model calls. --dry-run prints what would move.

    ops/reattach.py <room> [--dry-run]
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import config, store, taxonomy  # noqa: E402

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
DRY = "--dry-run" in sys.argv
ROOM = ARGS[0] if ARGS else "secplus"
SCOPE = f"{config.CLASSROOM_PREFIX}:{ROOM}"


def main() -> int:
    docs = store.list_documents(SCOPE)
    if not docs:
        print(f"no document in {SCOPE}")
        return 1
    doc_id = docs[0]["doc_id"]

    order = {c["chunk_id"]: int(c.get("ordinal") or 0)
             for c in store.chunks_for(SCOPE, doc_id)}
    board = store.pathway(SCOPE)
    objectives = {o["objective_id"]: o for o in board["objectives"]}
    axes = {a["name"]: a for a in store.axes_in_scope(SCOPE)}

    def owner(axis_name: str) -> dict | None:
        a = axes.get(axis_name)
        return None if a is None else taxonomy.owning_objective(
            a, board["objectives"], order)

    labelled = store.labelled_quests(SCOPE)
    moved, same, orphan = [], 0, 0
    for q in board["quests"]:
        if q["quest_id"] not in labelled:
            continue
        names = {lab["axis"] for lab in store.labels_for(SCOPE, q["quest_id"])}
        target = next((o for o in (owner(n) for n in sorted(names)) if o), None)
        if target is None:
            orphan += 1
            continue
        if target["objective_id"] == q["objective_id"]:
            same += 1
            continue
        moved.append((q, target))

    print(f"\n  {len(moved)} questions move, {same} already correct, "
          f"{orphan} have no objective to attach to\n")
    shown = {}
    for q, target in moved:
        was = objectives.get(q["objective_id"], {}).get("title", "(none)")
        key = (was, target["title"])
        if key not in shown:
            shown[key] = 0
            print(f"    {was[:44]:44s} -> {target['title'][:44]}")
        shown[key] += 1

    if DRY:
        print("\n  [dry-run] nothing written\n")
        return 0
    if moved:
        store.upsert_quests([{**q, "objective_id": target["objective_id"]}
                             for q, target in moved])
        store.refresh_catalog()
        print(f"\n  {len(moved)} questions reattached\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
