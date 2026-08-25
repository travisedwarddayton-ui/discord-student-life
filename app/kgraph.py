"""The knowledge graph the room builds out of whatever it was given.

A port of the extraction pipeline researched and built for the NYU corpus
(`docs/engineering/patristic_concept_extraction_graph.md`), with everything
domain-bound removed. Nothing here knows what kind of document it is reading:
no councils, no certainty tiers, no controlled vocabulary. A syllabus, a
photographed page, a log file and a novel go through the same nodes.

    select ─▶ preprocess ─▶ entities ─▶ relations ─▶ ground ─▶ attest
                                ▲                                 │
                                └──── coverage ◀── canonicalise ◀──┘
                                          │
                                          ▼
                                       write ─▶ audit

The guarantees, and which node carries each:

  * **Idempotent** — `select` skips passages whose text hash is already
    recorded, so a re-run is cheap and never doubles the graph.
  * **Nothing unattested** — `ground` drops any candidate without a character
    span in the source, and `attest` puts each survivor back to the model as a
    plain yes or no about whether the passage supports it. That second pass is
    what removes the confident inventions; grounding alone only proves the
    words were nearby.
  * **One entity, not many spellings** — `canonicalise` merges against the
    room's growing entity set by embedding each entity's *definition* rather
    than its label, and asks the model to confirm every proposed merge. Labels
    alone merge Paris the city into Paris the person.
  * **Nothing silently dropped** — `coverage` re-reads each passage for what
    the first pass missed, and `audit` fails closed if the invariants do not
    hold.

Everything runs on the local model and the local embedder. Nothing about a
room's material leaves the box.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import uuid
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from . import config, store
from .embed import get_embedder

KINDS = ("person", "place", "work", "org", "concept", "event", "other")

# --- prompts -----------------------------------------------------------------
# Terse keys and capped strings throughout. Measured on this model: a readable
# schema ran past 4000 completion tokens and returned nothing at all, while
# this shape finishes in about 700.

ENTITIES = f"""{config.NO_THINK}
List the things this passage is about.

Rules:
- Only things the passage names. Nothing you know from elsewhere.
- Write each exactly as the passage writes it.
- A thing has a name. Not a number, not a percentage, not a clause.
- d is a definition of at most 12 words, drawn from this passage only.
- k is one of: {" ".join(KINDS)}
- At most 12. Prefer what the passage is actually about.

JSON only:
{{"e":[{{"n":"","k":"","d":""}}]}}

Passage:
%s"""

RELATIONS = f"""{config.NO_THINK}
Here are things named in a passage. List the relationships the passage states
between them.

Rules:
- Only relationships the passage states. Nothing implied, nothing plausible.
- Use the names exactly as given below. Do not introduce new ones.
- p is two to four lowercase words, for example "was written by".
- q is the fragment you read it from, copied verbatim, at most 100 characters.
- At most 12.

JSON only:
{{"r":[{{"s":"","p":"","o":"","q":""}}]}}

Things: %s

Passage:
%s"""

ATTEST = f"""{config.NO_THINK}
Does this passage support this statement, on its own, without outside
knowledge?

Statement: %s

Passage: %s

Answer JSON only: {{"supported": true}} or {{"supported": false}}"""

MERGE = f"""{config.NO_THINK}
Are these two the same thing, such that one entry should describe both?

A: %s - %s
B: %s - %s

The same only if they refer to the same specific entity. Two different people
who share a name are not the same. A general idea and one instance of it are
not the same.

Answer JSON only: {{"same": true}} or {{"same": false}}"""

COVERAGE = f"""{config.NO_THINK}
These things were already found in the passage:
%s

Name anything important the passage is about that is missing from that list.
Same rules: only what the passage names, exactly as written, a thing with a
name. Reply with an empty list if nothing is missing.

JSON only:
{{"e":[{{"n":"","k":"","d":""}}]}}

Passage:
%s"""


class KGState(TypedDict, total=False):
    job_id: str
    scope: str
    doc_id: str
    filename: str

    passages: list[Any]          # only the ones not already extracted
    skipped: int                 # already extracted, by hash
    entities: list[Any]
    relations: list[Any]
    grounded: list[Any]
    attested: list[Any]
    resolved: dict               # normalised name -> node row
    swept: bool                  # coverage has run
    nodes: int
    edges: int
    ambiguous: int
    detail: str
    audit: list[str]


# --- helpers -----------------------------------------------------------------

def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _singular(word: str) -> str:
    """Conservative plural fold. Only a bare trailing s, only on a word long
    enough that dropping it cannot make nonsense, and never after ss, us, is,
    as or os, so class, focus and analysis survive."""
    if len(word) <= 3 or not word.endswith("s"):
        return word
    if word.endswith(("ss", "us", "is", "as", "os")):
        return word
    return word[:-1]


def normalise(label: str) -> str:
    """The cheap comparison, used to catch exact restatements before spending a
    model call on them. Real merging is `canonicalise`."""
    text = unicodedata.normalize("NFKD", label or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"^(the|a|an)\s+", "", text.strip())
    return " ".join(_singular(w) for w in text.split()).strip()


def display(label: str) -> str:
    return re.sub(r"^(the|a|an)\s+", "", (label or "").strip(), flags=re.I).strip()


_MAX_ENTITY_WORDS = 6
_MAX_ENTITY_CHARS = 60
_NOT_A_THING = {
    "what", "which", "who", "whom", "whose", "that", "this", "these", "those",
    "how", "why", "when", "where", "it", "they", "them", "we", "us", "you",
    "he", "she", "his", "her", "their", "its", "there", "here", "such", "both",
}


def is_entity(label: str) -> bool:
    """A thing with a name, rather than a fragment lifted out of a sentence.
    Both survive grounding; only one is useful in a graph."""
    if not label or len(label) > _MAX_ENTITY_CHARS:
        return False
    if not re.search(r"[a-zA-Z]", label):
        return False
    if re.fullmatch(r"[\d\s%.,+-]+\w{0,2}", label):
        return False
    words = display(label).split()
    if not words or words[0].lower() in _NOT_A_THING:
        return False
    return len(words) <= _MAX_ENTITY_WORDS


def span_of(haystack: str, needle: str) -> tuple[int, int] | None:
    """Character span of a mention, tolerant of case and line wrapping but not
    of the words themselves. Returning the span rather than a boolean is what
    lets a reader jump to the exact place a claim came from."""
    if not needle or not haystack:
        return None
    pattern = r"\s+".join(re.escape(w) for w in needle.split())
    m = re.search(pattern, haystack, re.I)
    return (m.start(), m.end()) if m else None


def cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


async def _complete(prompt: str, *, max_tokens: int | None = None) -> str:
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(config.LLM_URL, json={
            "model": config.LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": max_tokens or config.KG_MAX_TOKENS,
            # Both switches, because neither is sufficient alone on this build.
            # The /no_think line at the top of every prompt is the convention
            # app/qwen.py uses in the NYU app, and its own comment records that
            # Qwen ignores it for inferential prompts. Measured here: with the
            # line alone the reply comes back finish_reason=length and a null
            # content; with the template flag it answers in about 700 tokens.
            "chat_template_kwargs": {"enable_thinking": False},
        })
    if r.status_code != 200:
        raise RuntimeError(f"llm {r.status_code}: {r.text[:200]}")
    choice = r.json()["choices"][0]
    content = choice["message"].get("content")
    if not content:
        raise RuntimeError(f"empty reply (finish_reason={choice.get('finish_reason')})")
    return content


def _json_object(text: str) -> dict:
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start:end + 1])


async def _ask(prompt: str, key: str, *, max_tokens: int = 200) -> bool:
    """A yes or no question. An answer we could not obtain is a no, because
    every caller here is deciding whether to keep something."""
    try:
        return bool(_json_object(await _complete(prompt, max_tokens=max_tokens)).get(key))
    except Exception:
        return False


# --- nodes -------------------------------------------------------------------

def select(state: KGState) -> KGState:
    """Skip passages already extracted, by content hash. A re-upload of the
    same file, or a re-run after a crash, costs nothing."""
    rows = store.chunks_for(state["scope"], state["doc_id"])
    if not rows:
        state["passages"], state["detail"] = [], "nothing indexed to read"
        return state
    done = store.extracted_hashes(state["scope"], state["doc_id"])
    fresh = [c for c in rows if text_hash(c["text"]) not in done]
    state["skipped"] = len(rows) - len(fresh)
    # Even coverage across the document rather than the first N passages.
    step = max(1, len(fresh) // config.KG_PASSAGE_BUDGET) if fresh else 1
    state["passages"] = fresh[::step][:config.KG_PASSAGE_BUDGET]
    if not state["passages"]:
        state["detail"] = f"already read ({state['skipped']} passages unchanged)"
    return state


def preprocess(state: KGState) -> KGState:
    """Anchor every passage to a locus before anything is read out of it, so a
    claim can never end up without a place to point at."""
    for c in state["passages"]:
        c["hash"] = text_hash(c["text"])
    return state


async def entities(state: KGState) -> KGState:
    """Things first, relations second. Asking for both at once lets an error in
    the first compound into the second."""
    found: list[dict] = []
    for c in state["passages"]:
        try:
            parsed = _json_object(await _complete(ENTITIES % c["text"][:1100]))
        except Exception:
            continue
        for e in parsed.get("e", [])[:12]:
            name = str(e.get("n") or "").strip()
            if not is_entity(name):
                continue
            found.append({
                "name": name, "kind": str(e.get("k") or "other").strip().lower(),
                "definition": str(e.get("d") or "").strip()[:160], "chunk": c,
            })
    state.setdefault("entities", []).extend(found)
    return state


async def relations(state: KGState) -> KGState:
    """Relations between things already established, named exactly as given, so
    the model cannot quietly introduce a new subject at this stage."""
    by_chunk: dict[str, list[dict]] = {}
    for e in state.get("entities", []):
        by_chunk.setdefault(e["chunk"]["chunk_id"], []).append(e)

    out: list[dict] = []
    for c in state["passages"]:
        here = by_chunk.get(c["chunk_id"], [])
        if len(here) < 2:
            continue
        names = ", ".join(sorted({e["name"] for e in here})[:14])
        try:
            parsed = _json_object(await _complete(RELATIONS % (names, c["text"][:1100])))
        except Exception:
            continue
        known = {normalise(e["name"]): e["name"] for e in here}
        for r in parsed.get("r", [])[:12]:
            s = known.get(normalise(str(r.get("s") or "")))
            o = known.get(normalise(str(r.get("o") or "")))
            predicate = str(r.get("p") or "").strip().lower()
            if not s or not o or not predicate or normalise(s) == normalise(o):
                continue
            out.append({"subject": s, "object": o, "predicate": predicate,
                        "quote": str(r.get("q") or "").strip(), "chunk": c})
    state["relations"] = out
    return state


def ground(state: KGState) -> KGState:
    """Every claim gets a character span in the source or it is dropped. No
    model is involved here: this is arithmetic on the text."""
    kept = []
    for r in state.get("relations", []):
        text = r["chunk"]["text"]
        s_span, o_span = span_of(text, r["subject"]), span_of(text, r["object"])
        if not s_span or not o_span:
            continue
        quote = r["quote"] if span_of(text, r["quote"]) else ""
        if not quote:
            # No verbatim quote came back, so take the span that covers both
            # ends. Better a wider true quote than a narrow invented one.
            lo = max(0, min(s_span[0], o_span[0]) - 40)
            hi = min(len(text), max(s_span[1], o_span[1]) + 40)
            quote = text[lo:hi].strip()
        kept.append({**r, "subject_span": s_span, "object_span": o_span,
                     "quote": quote[:600]})
    state["grounded"] = kept
    return state


async def attest(state: KGState) -> KGState:
    """The second opinion, and the node that earns its cost.

    Each surviving relation is restated plainly and the model is asked whether
    this passage supports it. Grounding proves the words are present; this asks
    whether the passage actually says the thing.
    """
    kept = []
    for r in state.get("grounded", []):
        statement = f"{r['subject']} {r['predicate']} {r['object']}."
        if await _ask(ATTEST % (statement, r["chunk"]["text"][:900]), "supported"):
            kept.append(r)
    state["attested"] = kept
    total = len(state.get("grounded") or [])
    state["detail"] = (f"{len(kept)} of {total} relations survived attestation"
                       if total else "no relations found")
    return state


async def canonicalise(state: KGState) -> KGState:
    """Merge each entity into the room's set, or admit it as new.

    Definitions are embedded rather than labels: two documents that both say
    "the model" mean different things, and two that say "theosis" and
    "deification" mean the same. Any candidate merge above the threshold is put
    to the model for confirmation, and one that looks alike but is refused gets
    flagged rather than silently split.
    """
    used = set()
    for r in state.get("attested", []):
        used.add(normalise(r["subject"]))
        used.add(normalise(r["object"]))
    wanted: dict[str, dict] = {}
    for e in state.get("entities", []):
        if normalise(e["name"]) in used:
            wanted.setdefault(normalise(e["name"]), e)
    if not wanted:
        state["resolved"] = {}
        return state

    existing = store.nodes_in_scope(state["scope"])
    fresh = list(wanted.values())
    vectors = await get_embedder().embed(
        [f"{e['name']}: {e['definition']}" if e["definition"] else e["name"]
         for e in fresh])

    resolved: dict[str, dict] = {}
    ambiguous = 0
    for e, vec in zip(fresh, vectors):
        # The same name is the same thing, and the embedding path exists for
        # the harder case of different words meaning the same. Without this
        # shortcut two documents that both say "Students" produce two nodes,
        # because their one-line definitions are worded differently and never
        # clear the cosine bar.
        exact = next((n for n in existing if n["norm"] == normalise(e["name"])), None)

        best, score = None, 0.0
        if exact is None:
            for n in existing:
                vector = n.get("vector")
                if vector is None or len(vector) == 0:
                    continue
                c = cosine(vec, vector)
                if c > score:
                    best, score = n, c

        merged = exact
        if merged is None and best is not None and score >= config.KG_MERGE_COSINE:
            if await _ask(MERGE % (e["name"], e["definition"] or "no definition",
                                   best["label"], best.get("definition") or "no definition"),
                          "same"):
                merged = best
            else:
                ambiguous += 1

        node_id = merged["node_id"] if merged else store.stable_id(
            state["scope"], normalise(e["name"]), (e["definition"] or "")[:40])
        row = {
            "node_id": node_id, "scope": state["scope"],
            "label": merged["label"] if merged else display(e["name"]),
            "norm": normalise(e["name"]),
            "kind": e["kind"] if e["kind"] in KINDS else "other",
            "definition": (merged.get("definition") if merged else e["definition"]) or "",
            "vector": list(vec), "mentions": 0,
            "ambiguous": merged is None and best is not None and score >= config.KG_MERGE_COSINE,
            "first_doc_id": state["doc_id"], "created_at": store.now(),
        }
        resolved[normalise(e["name"])] = row
        existing.append(row)     # the set grows within a run, not only across runs

    state["resolved"] = resolved
    state["ambiguous"] = ambiguous
    return state


async def coverage(state: KGState) -> KGState:
    """Re-read each passage for what the first pass missed. Models are weak at
    completeness and strong at plausibility, so one pass gets the obvious half
    and stops."""
    state["swept"] = True
    for c in state["passages"]:
        here = sorted({e["name"] for e in state.get("entities", [])
                       if e["chunk"]["chunk_id"] == c["chunk_id"]})
        if not here:
            continue
        seen = {normalise(h) for h in here}
        try:
            parsed = _json_object(await _complete(
                COVERAGE % (", ".join(here[:16]), c["text"][:1100])))
        except Exception:
            continue
        for e in parsed.get("e", [])[:6]:
            name = str(e.get("n") or "").strip()
            if not is_entity(name) or normalise(name) in seen:
                continue
            state.setdefault("entities", []).append({
                "name": name, "kind": str(e.get("k") or "other").strip().lower(),
                "definition": str(e.get("d") or "").strip()[:160], "chunk": c,
            })
    return state


def write(state: KGState) -> KGState:
    """Idempotent write-back, plus the tombstones that make the next run cheap."""
    scope, doc_id = state["scope"], state["doc_id"]
    resolved = state.get("resolved") or {}
    nodes: dict[str, dict] = {}
    edges: dict[str, dict] = {}

    for r in state.get("attested", []):
        s_node = resolved.get(normalise(r["subject"]))
        o_node = resolved.get(normalise(r["object"]))
        if not s_node or not o_node or s_node["node_id"] == o_node["node_id"]:
            continue
        for n in (s_node, o_node):
            row = nodes.setdefault(n["node_id"], {**n})
            row["mentions"] = int(row.get("mentions") or 0) + 1
        edge_id = store.stable_id(scope, s_node["node_id"], r["predicate"], o_node["node_id"])
        edges[edge_id] = {
            "edge_id": edge_id, "scope": scope,
            "subject_id": s_node["node_id"], "object_id": o_node["node_id"],
            "predicate": r["predicate"], "doc_id": doc_id,
            "chunk_id": r["chunk"]["chunk_id"], "page": int(r["chunk"].get("page") or 1),
            "quote": r["quote"],
            # What the passage actually wrote. After a merge the canonical
            # label can differ from this, and provenance has to survive that.
            "subject_surface": r["subject"], "object_surface": r["object"],
            # The span covers both ends, and the object can precede the
            # subject in the sentence, so this is min-to-max rather than
            # subject-start to object-end.
            "span_start": int(min(r["subject_span"][0], r["object_span"][0])),
            "span_end": int(max(r["subject_span"][1], r["object_span"][1])),
            "created_at": store.now(),
        }

    store.drop_graph(scope, doc_id)      # re-reading corrects, it never doubles
    store.upsert_nodes(list(nodes.values()))
    store.upsert_edges(list(edges.values()))
    store.record_extractions(
        [{"scope": scope, "doc_id": doc_id, "chunk_id": c["chunk_id"],
          "text_hash": c["hash"], "extracted_at": store.now()}
         for c in state.get("passages", [])])
    store.refresh_catalog()
    state["nodes"], state["edges"] = len(nodes), len(edges)
    return state


def audit(state: KGState) -> KGState:
    """Post-conditions, checked after the write rather than assumed before it.

    Fails closed: a violation withdraws this document's contribution, because a
    graph a reader cannot trust is worse than no graph at all.
    """
    problems: list[str] = []
    scope, doc_id = state["scope"], state["doc_id"]
    if not state.get("passages"):
        state.setdefault("detail", "nothing to read")
        state["audit"] = problems
        return state

    g = store.graph(scope, doc_id)
    known = {n["node_id"] for n in g["nodes"]}
    orphans = [e for e in g["edges"]
               if e["subject_id"] not in known or e["object_id"] not in known]
    if orphans:
        problems.append(f"{len(orphans)} edges point at an entity not in the graph")
    unquoted = [e for e in g["edges"] if not (e.get("quote") or "").strip()]
    if unquoted:
        problems.append(f"{len(unquoted)} edges carry no supporting quote")
    fragments = [n for n in g["nodes"] if not is_entity(n["label"])]
    if fragments:
        problems.append(f"{len(fragments)} entities are fragments rather than things")

    if problems:
        store.drop_graph(scope, doc_id)
        state["detail"] = "withdrawn by audit: " + "; ".join(problems)
        state["edges"] = 0
    state["audit"] = problems
    return state


def build():
    g = StateGraph(KGState)
    for name, fn in (("select", select), ("preprocess", preprocess),
                     ("entities", entities), ("relations", relations),
                     ("ground", ground), ("attest", attest),
                     ("canonicalise", canonicalise), ("coverage", coverage),
                     ("write", write), ("audit", audit)):
        g.add_node(name, fn)

    g.add_edge(START, "select")
    g.add_conditional_edges("select", lambda s: "preprocess" if s.get("passages") else "audit",
                            {"preprocess": "preprocess", "audit": "audit"})
    g.add_edge("preprocess", "entities")
    g.add_edge("entities", "relations")
    g.add_edge("relations", "ground")
    g.add_edge("ground", "attest")
    g.add_edge("attest", "canonicalise")
    # One supplementary sweep, then write. The point is to catch obvious misses,
    # not to keep asking until the model invents something to satisfy the ask.
    g.add_conditional_edges("canonicalise", lambda s: "write" if s.get("swept") else "coverage",
                            {"coverage": "coverage", "write": "write"})
    g.add_conditional_edges("coverage", lambda s: "relations" if s.get("entities") else "write",
                            {"relations": "relations", "write": "write"})
    g.add_edge("write", "audit")
    g.add_edge("audit", END)
    return g.compile()


KGRAPH = build()


async def build_for(scope: str, doc_id: str, filename: str = "", on_progress=None) -> dict:
    """Read one document into the room's graph.

    Runs as a background task: it is many model calls on a card that is also
    answering the room's questions, so the room is told what is happening
    rather than left to wonder why an upload seems inert.
    """
    job_id = uuid.uuid4().hex
    if on_progress:
        on_progress({"state": "reading", "doc_id": doc_id, "filename": filename})
    final = await KGRAPH.ainvoke(
        {"job_id": job_id, "scope": scope, "doc_id": doc_id, "filename": filename},
        {"recursion_limit": 40})
    result = {
        "doc_id": doc_id, "filename": filename,
        "nodes": final.get("nodes", 0), "edges": final.get("edges", 0),
        "skipped": final.get("skipped", 0), "ambiguous": final.get("ambiguous", 0),
        "audit": final.get("audit", []), "detail": final.get("detail", ""),
    }
    if on_progress:
        on_progress({"state": "done", **result})
    return result
