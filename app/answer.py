"""Answering, as a small graph with a refusal gate.

    retrieve ─▶ weigh ─┬─▶ generate ─▶ attribute ─▶ respond
                       └─(nothing relevant)──────▶ decline

The gate matters more than the generation. A study tool that invents an answer
when the uploaded material does not contain one is worse than useless, so the
graph declines on thin evidence and every claim carries a page citation the
student can check.
"""
from __future__ import annotations

import re
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from . import config, store
from .embed import get_embedder

# LanceDB returns L2 distance for a normalised-vector index; anything past this
# is a different subject rather than a weaker match.
MAX_DISTANCE = 1.15

SYSTEM = (
    "You answer strictly from the numbered sources supplied. "
    "Cite the source number in square brackets after each claim, like [2]. "
    "If the sources do not contain the answer, say so plainly instead of "
    "reasoning from general knowledge. Be concise and concrete."
)


class AnswerState(TypedDict, total=False):
    tenant_id: str
    question: str
    doc_ids: list[str]
    hits: list[Any]
    answer: str
    citations: list[dict]
    grounded: bool
    declined: bool


async def retrieve(state: AnswerState) -> AnswerState:
    vector = (await get_embedder().embed([state["question"]], is_query=True))[0]
    state["hits"] = store.search_chunks(
        state["tenant_id"], vector, config.RETRIEVE_K, state.get("doc_ids") or None,
    )
    return state


def weigh(state: AnswerState) -> AnswerState:
    """Keep only passages close enough to be about the question at all."""
    kept = [h for h in state.get("hits", []) if float(h.get("_distance", 9.9)) <= MAX_DISTANCE]
    state["hits"] = kept[:config.RETRIEVE_K]
    return state


def has_evidence(state: AnswerState) -> str:
    return "generate" if state.get("hits") else "decline"


async def generate(state: AnswerState) -> AnswerState:
    sources = "\n\n".join(
        f"[{i + 1}] ({h['filename']}, p.{h['page']})\n{h['text'][:1600]}"
        for i, h in enumerate(state["hits"])
    )
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(config.LLM_URL, json={
            "model": config.LLM_MODEL,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Sources:\n{sources}\n\nQuestion: {state['question']}"},
            ],
            "temperature": 0.3, "max_tokens": config.ANSWER_MAX_TOKENS,
        })
    if r.status_code != 200:
        raise RuntimeError(f"llm {r.status_code}: {r.text[:200]}")
    choice = r.json()["choices"][0]
    content = choice["message"].get("content")
    if not content:
        raise RuntimeError(
            f"model returned no content (finish_reason={choice.get('finish_reason')})")
    state["answer"] = content.strip()
    return state


def attribute(state: AnswerState) -> AnswerState:
    """Resolve the bracket markers the model used back to real passages, and
    treat an answer that cited nothing as ungrounded."""
    used = {int(n) for n in re.findall(r"\[(\d+)\]", state.get("answer", ""))}
    hits = state["hits"]
    state["citations"] = [{
        "marker": n, "filename": hits[n - 1]["filename"], "page": int(hits[n - 1]["page"]),
        "doc_id": hits[n - 1]["doc_id"], "excerpt": hits[n - 1]["text"][:320],
    } for n in sorted(used) if 1 <= n <= len(hits)]
    state["grounded"] = bool(state["citations"])
    return state


def decline(state: AnswerState) -> AnswerState:
    state["declined"] = True
    state["grounded"] = False
    state["citations"] = []
    state["answer"] = (
        "Nothing in your uploaded material covers that. Upload the reading it "
        "comes from and ask again."
    )
    return state


def build():
    g = StateGraph(AnswerState)
    g.add_node("retrieve", retrieve)
    g.add_node("weigh", weigh)
    g.add_node("generate", generate)
    g.add_node("attribute", attribute)
    g.add_node("decline", decline)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "weigh")
    g.add_conditional_edges("weigh", has_evidence, {"generate": "generate", "decline": "decline"})
    g.add_edge("generate", "attribute")
    g.add_edge("attribute", END)
    g.add_edge("decline", END)
    return g.compile()


ANSWER = build()


async def ask(tenant_id: str, question: str, doc_ids: list[str] | None = None) -> dict:
    final = await ANSWER.ainvoke({
        "tenant_id": tenant_id, "question": question, "doc_ids": doc_ids or [],
    })
    return {
        "answer": final.get("answer", ""),
        "citations": final.get("citations", []),
        "grounded": bool(final.get("grounded")),
        "declined": bool(final.get("declined")),
    }
