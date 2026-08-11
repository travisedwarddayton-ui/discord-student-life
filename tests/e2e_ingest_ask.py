"""End-to-end exercise of the real pipeline against a real document.

Runs the ingest graph, then asks a question that can only be answered from the
uploaded file, then asks one that cannot, to prove the refusal gate fires.

    python tests/e2e_ingest_ask.py <path-to-document> "<question>"
"""
from __future__ import annotations

import asyncio
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import answer, extract, graph, store  # noqa: E402

TENANT = "discord:E2E-HARNESS"


async def main() -> None:
    path = pathlib.Path(sys.argv[1])
    question = sys.argv[2] if len(sys.argv) > 2 else "What is this document about?"
    data = path.read_bytes()
    mime = extract.resolve(None, path.name)

    print(f"file      {path.name}  ({len(data):,} bytes, {mime})")
    result = await graph.ingest(TENANT, path.name, mime, data)
    print("ingest    " + "  ".join(f"{k}={v}" for k, v in result.items() if k != "job_id"))

    print("\n--- idempotency: same bytes again ---")
    again = await graph.ingest(TENANT, path.name, mime, data)
    print(f"status={again['status']}  doc_id matches={again['doc_id'] == result['doc_id']}")
    rows = store.list_documents(TENANT)
    print(f"documents for tenant: {len(rows)} (must stay 1)")

    print(f"\n--- grounded question ---\n{question}")
    out = await answer.ask(TENANT, question)
    print(f"\ngrounded={out['grounded']} declined={out['declined']}")
    print(out["answer"])
    for c in out["citations"]:
        print(f"  [{c['marker']}] {c['filename']} p.{c['page']}")

    print("\n--- off-corpus question (refusal gate) ---")
    off = await answer.ask(TENANT, "What was the score of the 1994 FA Cup final?")
    print(f"declined={off['declined']}  ->  {off['answer'][:160]}")

    print("\n--- tenant isolation ---")
    other = store.list_documents("discord:SOMEONE-ELSE")
    print(f"documents visible to a different tenant: {len(other)} (must be 0)")
    try:
        store.list_documents("")
    except store.TenantRequired as exc:
        print(f"blank tenant refused: {exc}")


asyncio.run(main())
