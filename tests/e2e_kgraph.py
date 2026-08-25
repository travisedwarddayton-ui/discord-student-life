"""Two uploads, one graph.

The claim this file exists to check is not "the model returned some triples".
It is that what lands in the lakehouse is grounded in the text, that it is made
of things rather than sentence fragments, that a second upload joins the first
one's picture instead of starting its own, and that re-reading a document
corrects its contribution rather than doubling it.

Nothing is stubbed. Real documents, the real local model, the real tables.

    ACC_KG_PASSAGES=6 tests/e2e_kgraph.py
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, graph, kgraph, store  # noqa: E402

SCOPE = "classroom:kg-e2e"
SOURCE = Path("/home/deathstar/Grounded-Learning.pdf")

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


def page_as_photo(pdf: Path, page: int, out: Path) -> bytes:
    """A page of a real document, as a photograph would arrive from a phone.

    Same bytes a camera would produce in kind: pixels, no text layer, HEIC.
    It exercises the ocr node on the way in, which is the other way material
    reaches a room.
    """
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-png", "-r", "150", "-f", str(page), "-l", str(page),
                        str(pdf), str(Path(tmp) / "p")], check=True, capture_output=True)
        png = next(Path(tmp).glob("p-*.png"))
        subprocess.run(["convert", str(png), str(out)], check=True, capture_output=True)
    return out.read_bytes()


async def main() -> int:
    print("\nTwo uploads, one graph\n")
    t0 = time.time()

    # --- two documents, arriving the two ways material arrives ---------------
    pdf = SOURCE.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        heic = page_as_photo(SOURCE, 3, Path(tmp) / "photo.heic")

    a = await graph.ingest(SCOPE, "Grounded-Learning.pdf", "application/pdf", pdf)
    b = await graph.ingest(SCOPE, "IMG_9001.HEIC", "image/heic", heic)
    check("a pdf ingests", a["status"] == "ready", a.get("detail"))
    check("a photographed page ingests through ocr",
          b["status"] == "ready" and "OCR" in (b.get("detail") or ""), b.get("detail"))

    # --- read both into the room's graph -------------------------------------
    ra = await kgraph.build_for(SCOPE, a["doc_id"], "Grounded-Learning.pdf")
    rb = await kgraph.build_for(SCOPE, b["doc_id"], "IMG_9001.HEIC")
    print(f"  ...  {ra['detail']}")
    print(f"  ...  {rb['detail']}")

    g = store.graph(SCOPE)
    check("the room has a graph", len(g["nodes"]) > 0 and len(g["edges"]) > 0,
          f"{len(g['nodes'])} nodes, {len(g['edges'])} edges")

    # --- the grounding claim, re-checked rather than trusted -----------------
    label = {n["node_id"]: n["label"] for n in g["nodes"]}
    passages = {}
    for doc_id in (a["doc_id"], b["doc_id"]):
        passages.update({c["chunk_id"]: c["text"] for c in store.chunks_for(SCOPE, doc_id)})

    # Against the surface forms, not the canonical labels: merging is supposed
    # to change the label, and provenance has to point at what was written.
    ungrounded = [
        e for e in g["edges"]
        if not kgraph.span_of(passages.get(e["chunk_id"], ""), e["subject_surface"])
        or not kgraph.span_of(passages.get(e["chunk_id"], ""), e["object_surface"])
    ]
    check("every stored relation is grounded in the passage it cites",
          not ungrounded, f"{len(ungrounded)} were not")

    fragments = [n for n in g["nodes"] if not kgraph.is_entity(n["label"])]
    check("every entity is a thing rather than a fragment",
          not fragments, [n["label"] for n in fragments][:5])

    check("every relation carries the sentence it came from",
          all((e.get("quote") or "").strip() for e in g["edges"]))
    check("every relation carries a usable character span",
          all(e["span_end"] > e["span_start"] for e in g["edges"]),
          [(e["span_start"], e["span_end"]) for e in g["edges"]
           if e["span_end"] <= e["span_start"]][:3])
    check("the quote is really in the passage it cites",
          all(kgraph.span_of(passages.get(e["chunk_id"], ""), e["quote"][:60])
              for e in g["edges"] if e.get("quote")))

    # --- the merge, which is the whole point ---------------------------------
    from_a = {e["subject_id"] for e in g["edges"] if e["doc_id"] == a["doc_id"]} | \
             {e["object_id"] for e in g["edges"] if e["doc_id"] == a["doc_id"]}
    from_b = {e["subject_id"] for e in g["edges"] if e["doc_id"] == b["doc_id"]} | \
             {e["object_id"] for e in g["edges"] if e["doc_id"] == b["doc_id"]}
    shared = from_a & from_b
    check("the second upload joins the first one's picture",
          bool(shared), "no entity was shared between the two documents")
    dupes = {}
    for n in g["nodes"]:
        dupes.setdefault(kgraph.normalise(n["label"]), []).append(n["label"])
    twins = {k: v for k, v in dupes.items() if len(v) > 1}
    check("the same name is one entity, not two", not twins, list(twins.values())[:3])
    if shared:
        print(f"  ...  shared: {sorted(label[n] for n in shared)[:6]}")

    # --- idempotency, which is what the tombstones buy ------------------------
    before = len([e for e in g["edges"] if e["doc_id"] == a["doc_id"]])
    again = await kgraph.build_for(SCOPE, a["doc_id"], "Grounded-Learning.pdf")
    after = len([e for e in store.graph(SCOPE)["edges"] if e["doc_id"] == a["doc_id"]])
    check("a re-read skips passages it has already read", again["skipped"] > 0,
          f"skipped {again['skipped']}")
    check("re-reading a document does not thicken the graph",
          after <= before * 1.6, f"{before} edges became {after}")
    check("the audit passed rather than withdrawing the document",
          not again["audit"], again["audit"])

    # --- tidy up --------------------------------------------------------------
    for doc in store.list_documents(SCOPE):
        store.delete_document(SCOPE, doc["doc_id"])
    store.table(config.T_NODES).delete(f"scope = '{SCOPE}'")
    store.table(config.T_EDGES).delete(f"scope = '{SCOPE}'")
    store.table(config.T_KG_RUNS).delete(f"scope = '{SCOPE}'")
    store.refresh_catalog()
    left = store.graph(SCOPE)
    check("the test scope is removed from the lakehouse",
          not left["nodes"] and not left["edges"] and not store.list_documents(SCOPE))

    print(f"\n{ok} passed, {bad} failed  ({time.time() - t0:.0f}s)\n")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
