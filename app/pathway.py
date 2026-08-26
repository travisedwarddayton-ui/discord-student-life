"""The certification pathway, read out of the guide and nowhere else.

    read ─▶ domains ─▶ objectives ─▶ quests ─▶ ground ─▶ attest ─▶ commit ─▶ audit

A certification is the one kind of material that already comes with its own
structure: an exam guide states the domains, what each is worth, and the
objectives inside them. That structure is the game board, and the reason this
module refuses to invent any of it.

The rule the whole file exists to enforce: **every domain, objective and quest
must carry a character span in the uploaded guide.** A quest that cannot point
at the sentence that makes it true is dropped, not softened. This matters more
here than anywhere else in the service, because a plausible wrong answer in a
study game is not a bad answer, it is a taught error: the student remembers it,
repeats it in the exam, and blames themselves.

Nothing about Snowflake, or any other certification, appears below. The guide
is an upload. Anything the guide does not say is not in the game.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import config, kgraph, llm, store
from .embed import get_embedder

KINDS = ("recall", "apply", "discriminate")

DOMAINS = """Read this exam guide and list its domains.

A domain is a top level section the exam is divided into. The guide usually
states what each is worth as a percentage or a weighting.

Rules:
- Only domains this guide names. Do not add any you know of from elsewhere.
- name exactly as the guide writes it.
- w is the weighting as a number out of 100, or 0 if the guide gives none.
- q is the fragment you read it from, copied verbatim, at most 100 characters.

JSON only:
{"d":[{"name":"","w":0,"q":""}]}

Guide:
%s"""

OBJECTIVES = """This is part of an exam guide, from the domain "%s".

List the objectives it states for that domain: the things a candidate is
expected to be able to do or know.

An objective is a whole statement of a capability, usually numbered, such as
"1.2 Summarise fundamental security concepts" or "Task Statement 4.1: Compare
AWS pricing models". The bullet points underneath one are the topics it covers,
not objectives of their own: "Alerting", "Archiving" and "Alert tuning" are
parts of an objective about monitoring, not three objectives.

Rules:
- Only objectives written in this text. Nothing implied, nothing from
  elsewhere, nothing you think ought to be there.
- t is the objective, in the guide's own words, without its number.
- n is the number the guide gives it, exactly as written, or "" if it gives none.
- q is the fragment you read it from, copied verbatim, at most 100 characters.
- Do not list a bare topic or a sub-bullet as an objective.
- At most 12.

JSON only:
{"o":[{"t":"","n":"","q":""}]}

Text:
%s"""

QUESTS = """Write %d exam style questions for this single objective, using only
the text supplied.

Objective: %s

Rules:
- Every question must be answerable from the text below, and from nothing else.
- The right answer must appear in the text.
- Ask about the subject itself. Never ask about the exam: not its weightings,
  not how many questions it has, not what a domain or task statement is
  numbered. Those are about the paperwork.
- Each wrong option must be wrong in a specific way: a neighbouring service, a
  setting that applies elsewhere, a step in the wrong order, a limit that
  belongs to something else. Never a heading copied from another section, never
  something obviously silly, and never an option that is actually true.
- why explains the answer in one sentence, drawn from the text.
- q is the fragment that makes the answer correct, copied verbatim.
- k is one of: recall, apply, discriminate.

JSON only:
{"c":[{"k":"","p":"","a":"","x":["",""],"why":"","q":""}]}

Text:
%s"""

ATTEST = """Does this text state the answer to this question, on its own,
without outside knowledge?

Question: %s
Answer: %s

Text: %s

Answer JSON only: {"supported": true} or {"supported": false}"""

SUBJECT = """An exam guide describes two different things: the subject being
certified, and the guide's own structure (its domains, its numbering, its
weightings, how long the exam is).

Is this question about the SUBJECT, or about the guide's own structure?

Question: %s
Answer: %s

Answer JSON only: {"subject": true} if it is about the subject being certified,
{"subject": false} if it is about the guide's own structure."""

# The regexes below catch the obvious shapes for free, and a guide will always
# find a phrasing they do not cover. AWS produced "What is the intended audience
# for the AWS Certified Cloud Practitioner (CLF-C02) exam?" — grounded, correct,
# and testing nothing anybody is certified in. The same fix that worked for the
# taxonomy's schemes works here: ask, rather than adding a fourth pattern.
SUBJECT_QUEST = """A certification guide describes two different things: the
SUBJECT being certified, and the EXAM as an artifact.

Is this question about the subject, or about the exam itself?

Question: %s
Answer: %s

About the EXAM: its audience, length, cost, scoring, passing mark, question
formats, how its domains are numbered or weighted, what it is called.
About the SUBJECT: anything a candidate is expected to know or do in the field.

Answer JSON only, no other text.
  {"subject": true}   this question is about the subject
  {"subject": false}  this question is about the exam itself"""


WRONG = """Is this option a WRONG answer to this question, according to the
text? An option that is actually correct, or that the text supports, is not a
wrong answer.

Question: %s
Option: %s

Text: %s

Answer JSON only: {"wrong": true} or {"wrong": false}"""


class PathState(TypedDict, total=False):
    remaining: int
    scope: str
    doc_id: str
    pathway_id: str
    title: str

    passages: list[Any]
    domains: list[Any]
    objectives: list[Any]
    quests: list[Any]
    kept: list[Any]
    detail: str
    audit: list[str]
    counts: dict


# --- helpers -----------------------------------------------------------------

def _span(passage: dict, quote: str, fallback: str = "") -> tuple[int, int] | None:
    """Where in the guide this came from. A claim without one does not survive."""
    for candidate in (quote, fallback):
        if not candidate:
            continue
        found = kgraph.span_of(passage["text"], candidate[:120])
        if found:
            return found
    return None


def _weight(value: Any) -> float:
    try:
        w = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0
    return w if 0 < w <= 100 else 0.0


# --- nodes -------------------------------------------------------------------

def read(state: PathState) -> PathState:
    passages = store.chunks_for(state["scope"], state["doc_id"])
    state["passages"] = passages
    state["pathway_id"] = store.stable_id(state["scope"], state["doc_id"])
    if not passages:
        state["detail"] = "the guide has no indexed text to read"
    return state


# A guide numbers its own sections, and does it inconsistently: AWS writes
# "Domain 1: Cloud Concepts" in the outline and "Cloud Concepts" in the body,
# CompTIA writes "1.0 General Security Concepts". Two passages of the same
# guide therefore yield two names for one domain, and keying on the raw string
# stored both — four AWS domains became eight and the weightings summed to
# 200%, which is a wrong claim about the exam printed straight onto the board.
#
# The number is the guide's bookkeeping, not part of the domain's identity, so
# it comes off before the name is used or compared. The trailing separator is
# required so that a domain genuinely called "5G Security" or "3D Modelling"
# keeps its name.
_NUMBERING = re.compile(
    r"""^\s*
        (?:domain|section|part|module|area|unit|chapter)?   # the word, if any
        \s*
        [0-9]+(?:\.[0-9]+)*                                 # 1, 4, 1.0, 2.3.1
        \s*[:.)\-\u2013\u2014]?\s+                          # and a separator
    """,
    re.IGNORECASE | re.VERBOSE)


def _unnumber(name: str) -> str:
    """"Domain 1: Cloud Concepts" -> "Cloud Concepts". Never to nothing."""
    stripped = _NUMBERING.sub("", name).strip()
    return stripped or name.strip()


# One objective, written two ways, is two objectives as far as a stable id is
# concerned. Across repeated runs SY0-701 grew to 55 objectives for an exam
# that states about 28, because the model returned "Explain appropriate
# incident response activities" on one pass and the same sentence with a full
# stop on the next, and a passage wrapped mid-sentence put a newline inside a
# third. None of that is a difference in what a candidate must do, and all of
# it inflated the board and deflated every coverage number computed from it.
def _clean_title(title: str) -> str:
    """The same objective must produce the same string every time."""
    collapsed = " ".join(title.split())
    return _unnumber(collapsed).rstrip(" .;:").strip()


# An objective is a capability; the bullets under it are its topics. "Alerting"
# and "Archiving" are not things a candidate is examined on separately, and as
# board entries they are unanswerable.
def _is_objective(title: str) -> bool:
    return len(title.split()) >= 4 and len(title) >= 16


async def domains(state: PathState) -> PathState:
    """Domains, with what the guide says each is worth.

    Read across the whole guide rather than the first passage, because a guide
    states its weightings in one table and then never again.
    """
    # A guide states its weightings in one table and then never again, so look
    # where a weighting could be before spending a call on a page of prose.
    likely = [c for c in state["passages"] if "%" in c["text"]]
    pool = (likely or state["passages"])[:config.CERT_DOMAIN_PASSAGES]

    found: dict[str, dict] = {}
    for c in pool:
        try:
            parsed = llm.json_object(
                await llm.complete(DOMAINS % c["text"][:config.CERT_GUIDE_CHARS],
                                   max_tokens=1200))
        except Exception:
            continue
        for d in parsed.get("d", [])[:12]:
            raw = str(d.get("name") or "").strip()
            if not raw or len(raw) > 90:
                continue
            # Grounded against what the guide actually wrote, numbering and
            # all, before the numbering is dropped from the name we keep.
            span = _span(c, str(d.get("q") or ""), raw)
            if not span:
                continue                      # the guide does not say it here
            name = _unnumber(raw)
            key = kgraph.normalise(name)
            prior = found.get(key)
            weight = _weight(d.get("w"))
            if prior is None or (weight and not prior["weight"]):
                found[key] = {"name": name, "weight": weight, "chunk": c, "span": span}
    state["domains"] = list(found.values())
    return state


async def objectives(state: PathState) -> PathState:
    """The objectives inside each domain, each anchored to where it is written."""
    out: list[dict] = []
    for c in state["passages"]:
        for d in state["domains"]:
            # Only ask about a domain in passages that actually mention it.
            if not kgraph.span_of(c["text"], d["name"]):
                continue
            try:
                parsed = llm.json_object(await llm.complete(
                    OBJECTIVES % (d["name"], c["text"][:config.CERT_GUIDE_CHARS]),
                    max_tokens=1400))
            except Exception:
                continue
            for o in parsed.get("o", [])[:12]:
                raw = str(o.get("t") or "").strip()
                if not raw:
                    continue
                # Grounded against what the guide wrote, before it is tidied.
                span = _span(c, str(o.get("q") or ""), raw)
                if not span:
                    continue
                title = _clean_title(raw)
                if not _is_objective(title):
                    continue
                out.append({"domain": d["name"], "weight": d["weight"],
                            "title": title, "number": str(o.get("n") or "").strip(),
                            "chunk": c, "span": span})
    # A guide that numbers its objectives has told us which statements are
    # objectives, so believe it and drop the rest. A guide that numbers none
    # has not, and then everything that reads like a capability is kept.
    if any(o["number"] for o in out):
        out = [o for o in out if o["number"]]

    # One objective per domain, whatever wording it arrived in.
    seen, unique = set(), []
    for o in out:
        key = (kgraph.normalise(o["domain"]), kgraph.normalise(o["title"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(o)
    state["objectives"] = unique
    return state


async def quests(state: PathState) -> PathState:
    """Questions, written from the study material rather than from the guide.

    An exam guide is a table of contents. It states what a candidate should
    know and almost never states the thing itself, so questions written from it
    come out as trivia about its own numbering. The guide is the board; the
    material the room uploaded is what the questions are made of.

    Each objective retrieves the passages that actually discuss it from
    everything else on the shelf. If the room has nothing but the guide, the
    guide is used and the audit says so, because a board with no material
    behind it is a board of paperwork questions.

    Only objectives that have no questions yet, and only a budget per run.
    """
    board = store.pathway(state["scope"], state["pathway_id"])
    have = {q["objective_id"] for q in board["quests"]}

    todo = []
    for o in state["objectives"]:
        objective_id = store.stable_id(state["pathway_id"], o["domain"], o["title"])
        if objective_id not in have:
            todo.append(o)
    state["remaining"] = max(0, len(todo) - config.CERT_OBJECTIVE_BUDGET)

    embedder = get_embedder()
    out: list[dict] = []
    for o in todo[:config.CERT_OBJECTIVE_BUDGET]:
        for src in await _material_for(state, o, embedder):
            try:
                parsed = llm.json_object(await llm.complete(
                    QUESTS % (config.CERT_QUESTS_PER_OBJECTIVE, o["title"],
                              src["text"][:config.CERT_GUIDE_CHARS]),
                    max_tokens=2000))
            except Exception:
                continue
            for q in parsed.get("c", [])[:config.CERT_QUESTS_PER_OBJECTIVE]:
                prompt = str(q.get("p") or "").strip()
                answer = str(q.get("a") or "").strip()
                wrong = [str(x).strip() for x in (q.get("x") or []) if str(x).strip()]
                if not prompt or not answer or len(wrong) < 2:
                    continue
                out.append({
                    "objective": o, "kind": str(q.get("k") or "recall").strip().lower(),
                    "prompt": prompt, "answer": answer, "distractors": wrong[:3],
                    "why": str(q.get("why") or "").strip(),
                    "quote": str(q.get("q") or "").strip(), "chunk": src,
                })
    state["quests"] = out
    return state


async def _material_for(state: PathState, objective: dict, embedder) -> list[dict]:
    """The passages that actually discuss this objective, from the shelf.

    Retrieval rather than keyword match, because the guide says "perform data
    ingestion" and the material says "Firehose delivers to S3". Those share no
    words and are the same subject.
    """
    vector = (await embedder.embed([objective["title"]], is_query=True))[0]
    hits = store.search_chunks(state["scope"], vector,
                               config.CERT_SOURCES_PER_OBJECTIVE * 3, None)
    material = [h for h in hits if h["doc_id"] != state["doc_id"]]
    if material:
        return material[:config.CERT_SOURCES_PER_OBJECTIVE]
    # Nothing but the guide on the shelf. Use it, and let the audit say so.
    state["guide_only"] = True
    return [objective["chunk"]]


# A guide talks about itself as well as about the subject: how long the exam
# is, what each domain is worth, how it is scored. All of that is grounded, and
# none of it is the thing being certified. A student who can recite the
# weightings has learned the packaging.
_ABOUT_THE_EXAM = re.compile(
    r"scored content|of the exam|in the exam|exam content|exam guide|passing score|"
    r"weighting|weighted|what percentage|how (long|many|much)|number of questions|"
    r"question format|response type|task statement \d|domain \d|which domain", re.I)
# An answer that is only a percentage, a count, or a domain heading is the guide
# describing its own shape rather than the subject.
_SHAPE_ANSWER = re.compile(
    r"^[\d.]+\s*%?( of scored content)?$|^\d+\s*(minutes|questions|domains)?$|"
    r"^domain \d", re.I)


def _is_about_the_subject(q: dict) -> bool:
    """A guide talks about itself as well as about the subject: how long the
    exam is, what each domain is worth, how the objectives are numbered. All of
    it is grounded and none of it is the thing being certified. A student who
    can recite the weightings has learned the packaging."""
    if _ABOUT_THE_EXAM.search(q["prompt"]):
        return False
    return not _SHAPE_ANSWER.match(q["answer"].strip())


def ground(state: PathState) -> PathState:
    """The answer has to be in the guide, and has to be about the subject
    rather than about the exam's own packaging. Arithmetic, no model."""
    headings = {kgraph.normalise(d["name"]) for d in state.get("domains", [])}
    headings |= {kgraph.normalise(o["title"]) for o in state.get("objectives", [])}
    kept = []
    for q in state["quests"]:
        if not _is_about_the_subject(q):
            continue
        span = _span(q["chunk"], q["quote"], q["answer"])
        if not span:
            continue
        if q["kind"] not in KINDS:
            q["kind"] = "recall"
        # A distractor that repeats the answer is not a distractor, and one
        # that is simply a neighbouring domain or objective heading is
        # answerable from the table of contents rather than from the material.
        answer = kgraph.normalise(q["answer"])
        q["distractors"] = [
            d for d in q["distractors"]
            if kgraph.normalise(d) != answer and kgraph.normalise(d) not in headings]
        if len(q["distractors"]) < 2:
            continue
        kept.append({**q, "span": span})
    state["quests"] = kept
    return state


async def attest(state: PathState) -> PathState:
    """Three questions per quest, and all of them have to come back right.

    Is this about the subject at all, does the guide support the answer, and is
    each wrong option actually wrong? The last is the one that matters most. An
    unchecked distractor that happens to be true teaches the student something
    false and then marks them down for knowing it.
    """
    kept = []
    for q in state["quests"]:
        text = q["chunk"]["text"][:1200]
        # Asked first: it is the cheapest way to not spend the other calls on a
        # question that should not exist.
        if not await llm.yes_no(SUBJECT_QUEST % (q["prompt"], q["answer"]), "subject"):
            continue
        if not await llm.yes_no(ATTEST % (q["prompt"], q["answer"], text), "supported"):
            continue
        good = []
        for d in q["distractors"]:
            if await llm.yes_no(WRONG % (q["prompt"], d, text), "wrong"):
                good.append(d)
        if len(good) < 2:
            continue
        kept.append({**q, "distractors": good[:3]})
    state["kept"] = kept
    total = len(state.get("quests") or [])
    state["detail"] = (f"{len(kept)} of {total} questions held up against the guide"
                       if total else "no questions could be written from this guide")
    return state


def commit(state: PathState) -> PathState:
    scope, pathway_id = state["scope"], state["pathway_id"]
    # No wholesale drop: a run adds to the board rather than replacing it, and
    # stable ids mean re-reading the same objective corrects its row in place.
    store.upsert_pathway({
        "pathway_id": pathway_id, "scope": scope, "source_doc_id": state["doc_id"],
        "title": state.get("title") or "Certification pathway",
        "created_at": store.now(),
    })

    objective_rows, quest_rows = {}, []

    def objective_row(o: dict) -> str:
        objective_id = store.stable_id(pathway_id, o["domain"], o["title"])
        objective_rows.setdefault(objective_id, {
            "objective_id": objective_id, "pathway_id": pathway_id, "scope": scope,
            "domain": o["domain"], "domain_weight": float(o["weight"]),
            "title": o["title"], "detail": "", "ordinal": len(objective_rows),
            "chunk_id": o["chunk"]["chunk_id"],
            "span_start": int(o["span"][0]), "span_end": int(o["span"][1]),
            "created_at": store.now(),
        })
        return objective_id

    # Objectives are written as soon as they are found, whether or not they got
    # questions this pass. They are the board; questions fill it in.
    for o in state.get("objectives", []):
        objective_row(o)

    for q in state.get("kept", []):
        objective_id = objective_row(q["objective"])
        quest_rows.append({
            "quest_id": store.stable_id(objective_id, q["prompt"]),
            "objective_id": objective_id, "pathway_id": pathway_id, "scope": scope,
            "kind": q["kind"], "prompt": q["prompt"], "answer": q["answer"],
            "distractors": json.dumps(q["distractors"]), "why": q["why"],
            "chunk_id": q["chunk"]["chunk_id"],
            "span_start": int(q["span"][0]), "span_end": int(q["span"][1]),
            "created_at": store.now(),
        })

    store.upsert_objectives(list(objective_rows.values()))
    store.upsert_quests(quest_rows)
    store.refresh_catalog()
    board = store.pathway(scope, pathway_id)
    state["counts"] = {
        "domains_found": len(state.get("domains") or []),
        "objectives_written": len(objective_rows), "quests_written": len(quest_rows),
        "objectives_total": len(board["objectives"]), "quests_total": len(board["quests"]),
        "objectives_remaining": int(state.get("remaining") or 0),
    }
    return state


def audit(state: PathState) -> PathState:
    """Post-conditions. Fails closed, and reports coverage rather than implying it.

    The brief asked for every domain and every topic to be covered. The honest
    thing a machine can say is which of the domains it found in the guide came
    out with objectives and questions attached, and which did not. Silence about
    a gap reads as completeness, and completeness is exactly the claim a student
    would rely on.
    """
    problems: list[str] = []
    scope = state["scope"]
    pathway_id = state.get("pathway_id", "")
    if not state.get("passages"):
        state["audit"] = ["the guide had no indexed text"]
        return state

    board = store.pathway(scope, pathway_id)
    found = {kgraph.normalise(d["name"]) for d in state.get("domains", [])}
    covered = {kgraph.normalise(o["domain"]) for o in board["objectives"]}
    missing = sorted(found - covered)
    if missing:
        problems.append(f"{len(missing)} of {len(found)} domains produced no objective")

    bare = [o for o in board["objectives"]
            if not any(q["objective_id"] == o["objective_id"] for q in board["quests"])]
    if bare:
        problems.append(f"{len(bare)} objectives have no question")

    unweighted = [o for o in board["objectives"] if not o["domain_weight"]]
    if unweighted:
        problems.append(
            f"{len(unweighted)} objectives carry no weighting, so their share of the "
            "exam is unknown and the board cannot be scored against it")

    for q in board["quests"]:
        if q["span_end"] <= q["span_start"]:
            problems.append("a question has no usable span in the guide")
            break

    state["audit"] = problems
    return state


def build():
    g = StateGraph(PathState)
    for name, fn in (("read", read), ("domains", domains), ("objectives", objectives),
                     ("quests", quests), ("ground", ground), ("attest", attest),
                     ("commit", commit), ("audit", audit)):
        g.add_node(name, fn)
    g.add_edge(START, "read")
    g.add_conditional_edges("read", lambda s: "domains" if s.get("passages") else "audit",
                            {"domains": "domains", "audit": "audit"})
    g.add_conditional_edges("domains", lambda s: "objectives" if s.get("domains") else "audit",
                            {"objectives": "objectives", "audit": "audit"})
    g.add_conditional_edges("objectives", lambda s: "quests" if s.get("objectives") else "audit",
                            {"quests": "quests", "audit": "audit"})
    g.add_edge("quests", "ground")
    g.add_edge("ground", "attest")
    g.add_edge("attest", "commit")
    g.add_edge("commit", "audit")
    g.add_edge("audit", END)
    return g.compile()


PATHWAY = build()


async def build_for(scope: str, doc_id: str, title: str = "", on_progress=None) -> dict:
    """Turn an uploaded exam guide into a pathway.

    Slow on purpose: several model calls per objective, each of them a check
    rather than a generation. It runs in the background and reports as it goes.
    """
    if on_progress:
        on_progress({"state": "reading the guide", "doc_id": doc_id})
    final = await PATHWAY.ainvoke(
        {"scope": scope, "doc_id": doc_id, "title": title,
         "job_id": uuid.uuid4().hex}, {"recursion_limit": 30})
    result = {
        "pathway_id": final.get("pathway_id", ""), "doc_id": doc_id,
        **(final.get("counts") or {}),
        "audit": final.get("audit", []), "detail": final.get("detail", ""),
    }
    if on_progress:
        on_progress({"state": "done", **result})
    return result
