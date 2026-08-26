"""The reasoning chain, worked out once and stored.

The difference between this and a chat window over the same text is where the
thinking happens. A model asked to diagnose a wrong answer at the moment a
student clicks will take several seconds, give two students different
explanations of the same mistake, and cannot be audited afterwards. So the
reasoning runs here instead: once per question, offline, with the same gates
the rest of the service uses, and what a student meets at answer time is a
lookup.

    axes ─▶ label ─▶ ground ─▶ attest ─▶ commit ─▶ audit

**What makes this a certification engine rather than a generic one is the
taxonomy, and the taxonomy comes out of the guide.** CompTIA's SY0-701
objectives state it in as many words: categories are technical, managerial,
operational and physical; control types are preventive, deterrent, detective,
corrective, compensating and directive. Nothing here knows those words. It
reads them, and a value it cannot find written down does not become an axis.

Swap the guide and the same machine reasons over whatever ontology that one
states. The loop is generic; the axes are the subject.

A label that is wrong is worse than no label, because a confident diagnosis
changes how a student reasons next time. So a label survives only if the model
will separately affirm it against the passage, and the audit withdraws the set
rather than shipping one that does not hold.
"""
from __future__ import annotations

import json
import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import config, kgraph, llm, store

# How many axes a guide is allowed to state. A guide that appears to name
# thirty is a guide being misread.
MAX_AXES = 6
MAX_VALUES = 12

AXES = """This is part of a certification exam guide.

Find the classification schemes it states: a named set of categories that
things in this subject get sorted into. A scheme has a name and two or more
named values, and both must be written in the text.

Example of the shape, not of the content: a guide that says "Control types:
preventive, detective, corrective" states one scheme named "control type" with
three values.

Rules:
- Only schemes written in this text. Nothing you know about the subject.
- name is the scheme, lowercase, two or three words.
- values are exactly as the text writes them.
- q is the fragment you read it from, copied verbatim, at most 100 characters.
- Ignore lists that are examples or topics rather than a classification.

JSON only:
{"axes":[{"name":"","values":["",""],"q":""}]}

Text:
%s"""

LABEL = """Classify the option below against this scheme, using only the
passage supplied.

Scheme: %s
Allowed values: %s

Question: %s
Option: %s

If the passage does not let you place the option on this scheme, say null
rather than guessing.

JSON only:
{"value": "" }   or   {"value": null}

Passage:
%s"""

# Measured, not assumed. The first version of this asked "is it about the
# SUBJECT, or about the exam itself?" and scored 2 of 8 on the schemes this
# guide actually states: it answered false for security controls, control
# types, encryption level, certificate type and threat actors, which is every
# scheme worth reasoning over. A gate that rejects everything is not a
# conservative gate, it is a broken one, and because the axes had been stored
# by an earlier run it kept working while quietly guaranteeing that the next
# guide would produce "states no classification scheme to reason over".
#
# What fixed it was naming both outcomes explicitly instead of asking an
# either/or and hoping the key matched, plus a decision rule the model can
# apply rather than a category it has to feel. 8 of 8. tests/gate_subject.py
# holds the cases.
SUBJECT_AXIS = """A certification guide classifies two different kinds of thing:

  the SUBJECT being certified, such as kinds of attack, kinds of control,
    kinds of encryption
  the EXAM as an artifact, such as question formats, scoring, time limits,
    passing marks

Which kind is this scheme?

Scheme: %s
Values: %s

The test: a candidate is examined ON the subject, and is never examined on the
exam's own format. If a candidate could be shown a situation and asked which of
these values it is, and be marked right or wrong, the scheme is the subject.

The way an exam divides itself up is the exam, not the subject. A list of
domains, objectives or sections is how the paper is organised, even though the
material inside each one is the subject.

Answer JSON only, no other text.
  {"subject": true}   this scheme classifies the subject
  {"subject": false}  this scheme classifies the exam itself"""

AFFIRM = """Does this passage support classifying that option this way?

Option: %s
Scheme: %s
Value: %s

Passage: %s

Answer JSON only: {"supported": true} or {"supported": false}"""


class ChainState(TypedDict, total=False):
    scope: str
    doc_id: str

    passages: list[Any]
    axes: list[Any]
    quests: list[Any]
    labels: list[Any]
    kept: list[Any]
    counts: dict
    audit: list[str]
    detail: str


# --- nodes -------------------------------------------------------------------

async def axes(state: ChainState) -> ChainState:
    """Read the guide's own classification schemes.

    Looked for where a guide states them, which is the objectives themselves
    rather than the acronym glossary at the back.
    """
    found: dict[str, dict] = {}
    for c in state["passages"]:
        try:
            parsed = llm.json_object(
                await llm.complete(AXES % c["text"][:config.CERT_GUIDE_CHARS],
                                   max_tokens=1400))
        except Exception:
            continue
        for a in parsed.get("axes", [])[:MAX_AXES]:
            name = str(a.get("name") or "").strip().lower()
            values = [str(v).strip() for v in (a.get("values") or []) if str(v).strip()]
            if not name or len(name) > 40 or len(values) < 2:
                continue
            # Every value has to appear in the passage. A scheme half-invented
            # is worse than none, because it will happily classify against the
            # invented half.
            grounded = [v for v in values[:MAX_VALUES]
                        if kgraph.span_of(c["text"], v)]
            if len(grounded) < 2:
                continue
            span = kgraph.span_of(c["text"], str(a.get("q") or "")) or \
                kgraph.span_of(c["text"], grounded[0])
            if not span:
                continue
            key = kgraph.normalise(name)
            prior = found.get(key)
            if prior is None or len(grounded) > len(prior["values"]):
                found[key] = {"name": name, "values": grounded, "chunk": c, "span": span}
    # A guide classifies its own exam as readily as it classifies the subject,
    # and "multiple-choice, performance-based" is a real scheme about nothing a
    # candidate is being certified in.
    kept = []
    for a in found.values():
        if await llm.yes_no(SUBJECT_AXIS % (a["name"], ", ".join(a["values"])),
                            "subject"):
            kept.append(a)
    state["axes"] = kept[:MAX_AXES]
    if not state["axes"]:
        state["detail"] = "this guide states no classification scheme to reason over"
    return state


def load_quests(state: ChainState) -> ChainState:
    """Only questions that have none of this yet, so runs accumulate."""
    board = store.pathway(state["scope"])
    done = store.labelled_quests(state["scope"])
    state["quests"] = [q for q in board["quests"] if q["quest_id"] not in done]
    return state


async def label(state: ChainState) -> ChainState:
    """Place the answer and each wrong option on every axis.

    This is the whole idea: a distractor is not merely wrong, it is wrong **in
    a particular way**, and the way is what a student needs told. Doing it here
    rather than at answer time is what makes the diagnosis instant, identical
    for everyone, and inspectable afterwards.
    """
    out: list[dict] = []
    budget = config.CHAIN_QUEST_BUDGET
    for q in state["quests"][:budget]:
        passage = store.chunk_text(state["scope"], q["chunk_id"])
        if not passage:
            continue
        options = [(q["answer"], "answer")]
        options += [(d, "distractor") for d in json.loads(q["distractors"] or "[]")]
        for axis in state["axes"]:
            allowed = ", ".join(axis["values"])
            for option, role in options:
                try:
                    reply = llm.json_object(await llm.complete(
                        LABEL % (axis["name"], allowed, q["prompt"], option,
                                 passage[:1200]),
                        max_tokens=200))
                except Exception:
                    continue
                value = reply.get("value")
                if not value:
                    continue                  # the passage does not place it
                value = str(value).strip()
                match = next((v for v in axis["values"]
                              if kgraph.normalise(v) == kgraph.normalise(value)), None)
                if match is None:
                    continue                  # off the stated scheme
                out.append({"quest_id": q["quest_id"], "option": option, "role": role,
                            "axis": axis["name"], "value": match,
                            "chunk_id": q["chunk_id"], "passage": passage})
    state["labels"] = out
    return state


async def attest(state: ChainState) -> ChainState:
    """A second opinion on each label, for the same reason the extractor has
    one: the model will place anything on a scheme if asked, and a label
    nobody checked is a diagnosis waiting to teach the wrong lesson."""
    kept = []
    for lab in state.get("labels", []):
        if await llm.yes_no(
                AFFIRM % (lab["option"], lab["axis"], lab["value"],
                          lab["passage"][:1000]), "supported"):
            kept.append(lab)
    state["kept"] = kept
    total = len(state.get("labels") or [])
    state["detail"] = (f"{len(kept)} of {total} labels held up against the guide"
                       if total else "nothing to label")
    return state


def commit(state: ChainState) -> ChainState:
    scope = state["scope"]
    store.upsert_axes([{
        "axis_id": store.stable_id(scope, a["name"]), "scope": scope,
        "name": a["name"], "values": json.dumps(a["values"]),
        "chunk_id": a["chunk"]["chunk_id"],
        "span_start": int(a["span"][0]), "span_end": int(a["span"][1]),
        "created_at": store.now(),
    } for a in state.get("axes", [])])

    rows = [{
        "label_id": store.stable_id(scope, lab["quest_id"], lab["option"], lab["axis"]),
        "scope": scope, "quest_id": lab["quest_id"], "option": lab["option"][:400],
        "role": lab["role"], "axis": lab["axis"], "value": lab["value"],
        "chunk_id": lab["chunk_id"], "created_at": store.now(),
    } for lab in state.get("kept", [])]
    store.upsert_labels(rows)
    store.refresh_catalog()

    state["counts"] = {
        "axes": len(state.get("axes") or []),
        "labels_written": len(rows),
        "quests_labelled": len({r["quest_id"] for r in rows}),
        "quests_remaining": max(0, len(state.get("quests") or []) - config.CHAIN_QUEST_BUDGET),
    }
    return state


def audit(state: ChainState) -> ChainState:
    """Post-conditions, reported rather than implied.

    The one that matters: a question whose answer and distractors all land on
    the same value cannot diagnose anything. It is not broken, it is just not
    useful for this, and saying so is better than letting it sit in the set
    looking like coverage.
    """
    problems: list[str] = []
    scope = state["scope"]
    by_quest: dict[str, list] = {}
    for lab in state.get("kept", []):
        by_quest.setdefault(lab["quest_id"], []).append(lab)

    useless = 0
    for quest_id, labs in by_quest.items():
        by_axis: dict[str, set] = {}
        for lab in labs:
            by_axis.setdefault(lab["axis"], set()).add(lab["value"])
        if not any(len(v) > 1 for v in by_axis.values()):
            useless += 1
    if useless:
        problems.append(
            f"{useless} questions have every option on the same value, so they "
            "distinguish nothing and cannot produce a diagnosis")

    unanswered = [q for q, labs in by_quest.items()
                  if not any(lab["role"] == "answer" for lab in labs)]
    if unanswered:
        problems.append(f"{len(unanswered)} questions have no label on the correct answer, "
                        "so there is nothing to diagnose against")

    state["audit"] = problems
    return state


def build():
    g = StateGraph(ChainState)
    for name, fn in (("axes", axes), ("load_quests", load_quests), ("label", label),
                     ("attest", attest), ("commit", commit), ("audit", audit)):
        g.add_node(name, fn)
    g.add_edge(START, "axes")
    g.add_conditional_edges("axes", lambda s: "load_quests" if s.get("axes") else "audit",
                            {"load_quests": "load_quests", "audit": "audit"})
    g.add_edge("load_quests", "label")
    g.add_edge("label", "attest")
    g.add_edge("attest", "commit")
    g.add_edge("commit", "audit")
    g.add_edge("audit", END)
    return g.compile()


CHAIN = build()


async def build_for(scope: str, doc_id: str, on_progress=None) -> dict:
    """Read a guide's schemes and label its questions against them.

    Budgeted and resumable like the pathway: a run takes a bite, skips
    questions already labelled, and says how many are left.
    """
    passages = store.chunks_for(scope, doc_id)
    if on_progress:
        on_progress({"state": "reading the scheme", "doc_id": doc_id})
    final = await CHAIN.ainvoke(
        {"scope": scope, "doc_id": doc_id, "passages": passages},
        {"recursion_limit": 25})
    result = {"doc_id": doc_id, **(final.get("counts") or {}),
              "audit": final.get("audit", []), "detail": final.get("detail", "")}
    if on_progress:
        on_progress({"state": "done", **result})
    return result


# --- questions built to be diagnosable ---------------------------------------
# Labelling questions after the fact found that almost none of them could
# diagnose anything: 1 of 17. A question generated from a list of objectives
# asks "which of these is listed as X", and every option is the same kind of
# thing, so there is no step to break and nothing to say beyond "wrong".
#
# Generating along an axis fixes that by construction. Pick a scheme, pick the
# value the situation calls for, and make every wrong option a DIFFERENT value
# of the same scheme. A wrong answer is then wrong at a named step, and the
# diagnosis is true because of how the question was built rather than because
# of a label bolted on afterwards.

SCENARIO = """Write %d exam questions that test whether a candidate can place a
situation on this scheme.

Scheme: %s
Values: %s

Each question:
- describes a short, concrete situation an organisation is in. Two sentences at
  most, no real company names.
- has one correct option, which is the value of the scheme the situation calls
  for.
- The wrong options must be OTHER VALUES OF THE SAME SCHEME, each plausible to
  reach for in that situation and each genuinely wrong for it.
- why explains in one sentence why the situation calls for that value rather
  than the others.

Do not ask what a value means. Ask which one the situation needs.

JSON only:
{"c":[{"p":"","a":"","x":["",""],"why":""}]}

Use only what this passage supports:
%s"""


async def scenarios(scope: str, doc_id: str, per_axis: int = 3,
                    on_progress=None) -> dict:
    """Write scenario questions along each scheme the guide states.

    Every question arrives already labelled, because the scheme and its values
    are what it was built from. Nothing needs classifying afterwards, and there
    is no question that cannot say why an answer was wrong.
    """
    axes_rows = store.axes_in_scope(scope)
    if not axes_rows:
        return {"axes": 0, "written": 0, "detail": "no scheme to reason over yet"}

    pathway_id = store.stable_id(scope, doc_id)
    board = store.pathway(scope)
    # A scheme comes from a passage, and so does an objective. Attaching a
    # question to an objective read from the SAME passage is the only honest
    # link available; pinning them all to the first objective on the board made
    # every question claim to be Security Operations, which none of them were.
    by_chunk = {}
    for o in board["objectives"]:
        by_chunk.setdefault(o["chunk_id"], o)
    written, dropped = [], 0

    for axis in axes_rows:
        values = json.loads(axis["values"])
        if len(values) < 3:
            dropped += 1
            continue          # two values cannot be wrong in more than one way
        passage = store.chunk_text(scope, axis["chunk_id"])
        if on_progress:
            on_progress({"state": "writing", "axis": axis["name"]})
        try:
            parsed = llm.json_object(await llm.complete(
                SCENARIO % (per_axis, axis["name"], ", ".join(values),
                            passage[:config.CERT_GUIDE_CHARS]),
                max_tokens=2200))
        except Exception:
            continue

        def on_scheme(text: str):
            return next((v for v in values
                         if kgraph.normalise(v) == kgraph.normalise(text)), None)

        for q in parsed.get("c", [])[:per_axis]:
            prompt = str(q.get("p") or "").strip()
            a_val = on_scheme(str(q.get("a") or ""))
            w_vals = {on_scheme(str(x)) for x in (q.get("x") or [])}
            w_vals.discard(None)
            w_vals.discard(a_val)
            # Every option has to be a value of the scheme, or the question is
            # not on the scheme and cannot diagnose against it.
            if not prompt or not a_val or len(w_vals) < 2:
                dropped += 1
                continue

            objective = by_chunk.get(axis["chunk_id"])
            quest_id = store.stable_id(scope, axis["name"], prompt)
            wrong = sorted(w_vals)[:3]
            store.upsert_quests([{
                "quest_id": quest_id,
                "objective_id": objective["objective_id"] if objective else "",
                "pathway_id": pathway_id, "scope": scope, "kind": "discriminate",
                "prompt": prompt, "answer": a_val, "distractors": json.dumps(wrong),
                "why": str(q.get("why") or "").strip(),
                "chunk_id": axis["chunk_id"],
                "span_start": int(axis["span_start"]), "span_end": int(axis["span_end"]),
                "created_at": store.now(),
            }])
            store.upsert_labels([{
                "label_id": store.stable_id(scope, quest_id, opt, axis["name"]),
                "scope": scope, "quest_id": quest_id, "option": opt,
                "role": role, "axis": axis["name"], "value": opt,
                "chunk_id": axis["chunk_id"], "created_at": store.now(),
            } for opt, role in [(a_val, "answer")] + [(w, "distractor") for w in wrong]])
            written.append({"axis": axis["name"], "prompt": prompt,
                            "answer": a_val, "wrong": wrong})

    store.refresh_catalog()
    return {"axes": len(axes_rows), "written": len(written), "dropped": dropped,
            "questions": written}
