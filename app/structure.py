"""Course structure, derived rather than synced.

The Accelerator gets Course -> Assignment -> Reading from an institution's LMS.
A student uploading their own material has no LMS, but they do have the document
that already contains that structure: the syllabus. Two graphs here.

**Reading a syllabus**

    detect ─┬─▶ extract ─▶ validate ─┬─▶ commit
            │       ▲                │
            │       └─── repair ◀────┘
            └─(not a syllabus)──────────▶ skip

`validate` is a real gate, not a schema check. A model asked for a course
schedule will happily return plausible-looking assignments it invented from the
prose around a date, so validation checks that every extracted title actually
appears in the source text and drops the ones that do not. `repair` feeds the
specific failures back and re-extracts, within a budget.

**Filing a reading**

    candidates ─▶ adjudicate ─▶ file
                                  └─(low confidence)─▶ leave unfiled

Retrieval narrows the field by embedding, then the model decides, and anything
under the confidence floor stays unfiled. A reading filed under the wrong week
is worse than one sitting in an inbox, because the student trusts the filing.
"""
from __future__ import annotations

import json
import re
from typing import Any, TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from . import config, store
from .embed import get_embedder

MAX_REPAIRS = 2
# How much of the syllabus the model sees. Enough for a schedule table, short
# enough to stay inside the 24k context the local model serves.
SYLLABUS_CHARS = 14000


async def _complete(prompt: str, *, max_tokens: int = 1400, temperature: float = 0.1) -> str:
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(config.LLM_URL, json={
            "model": config.LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature, "max_tokens": max_tokens,
        })
    if r.status_code != 200:
        raise RuntimeError(f"llm {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


def _json_object(text: str) -> dict:
    """Pull the first JSON object out of a reply, tolerating a fenced block or
    a sentence of preamble."""
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start:end + 1])


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --- syllabus graph ----------------------------------------------------------

class SyllabusState(TypedDict, total=False):
    tenant_id: str
    doc_id: str
    filename: str
    text: str

    is_syllabus: bool
    course: dict
    assignments: list[Any]
    problems: list[Any]
    attempt: int
    committed: dict


async def detect(state: SyllabusState) -> SyllabusState:
    reply = await _complete(
        "Is the document below a course syllabus, outline, or schedule: something "
        "that names a course and lists its work or readings? Answer with JSON "
        '{"is_syllabus": true|false, "why": "..."} and nothing else.\n\n'
        f"{state['text'][:4000]}",
        max_tokens=150,
    )
    try:
        state["is_syllabus"] = bool(_json_object(reply).get("is_syllabus"))
    except Exception:
        state["is_syllabus"] = False
    return state


def is_syllabus(state: SyllabusState) -> str:
    return "extract" if state.get("is_syllabus") else "skip"


async def extract(state: SyllabusState) -> SyllabusState:
    problems = state.get("problems") or []
    correction = ""
    if problems:
        correction = (
            "\n\nYour previous attempt had these problems. Fix them, and do not "
            "include anything you cannot find verbatim in the document:\n"
            + "\n".join(f"- {p}" for p in problems)
        )

    reply = await _complete(
        "Extract the course structure from this syllabus. Return JSON only:\n"
        "{\n"
        '  "course": {"code": "", "title": "", "term": "", "instructor": ""},\n'
        '  "assignments": [\n'
        '    {"title": "", "kind": "essay|exam|reading|presentation|other",\n'
        '     "due_date": "YYYY-MM-DD or empty", "description": ""}\n'
        "  ]\n"
        "}\n"
        "Rules: copy titles exactly as they appear. Leave a field empty rather "
        "than guessing. Include every graded item and every dated reading. Do "
        "not invent due dates that are not written down."
        f"{correction}\n\n{state['text'][:SYLLABUS_CHARS]}",
        max_tokens=2200,
    )
    try:
        parsed = _json_object(reply)
    except Exception as exc:
        state["course"], state["assignments"] = {}, []
        state["problems"] = [f"reply was not valid JSON ({exc})"]
        return state

    state["course"] = parsed.get("course") or {}
    state["assignments"] = [a for a in (parsed.get("assignments") or []) if isinstance(a, dict)]
    return state


def validate(state: SyllabusState) -> SyllabusState:
    """Keep only what the document actually says.

    The check that matters is groundedness: a title the model produced but that
    appears nowhere in the source was invented, and inventing a student's
    coursework is the one failure this feature cannot survive.
    """
    problems: list[str] = []
    haystack = re.sub(r"\s+", " ", state["text"]).lower()

    course = state.get("course") or {}
    if not (course.get("title") or "").strip():
        problems.append("course.title is empty")

    kept, dropped = [], []
    for a in state.get("assignments") or []:
        title = (a.get("title") or "").strip()
        if not title:
            dropped.append("an assignment had no title")
            continue
        probe = re.sub(r"\s+", " ", title).lower()[:60]
        if probe not in haystack:
            dropped.append(f"{title!r} does not appear in the document")
            continue
        due = (a.get("due_date") or "").strip()
        if due and not _DATE.match(due):
            a["due_date"] = ""      # unparseable beats wrong
        kept.append(a)

    state["assignments"] = kept
    if dropped:
        problems.extend(dropped[:6])
    if not kept:
        problems.append("no assignment survived grounding")
    state["problems"] = problems
    return state


def after_validate(state: SyllabusState) -> str:
    if not state.get("problems"):
        return "commit"
    if int(state.get("attempt", 0)) >= MAX_REPAIRS:
        # Commit whatever survived. Partial structure grounded in the document
        # beats none, and the unfiled tray catches the rest.
        return "commit" if state.get("assignments") else "skip"
    return "repair"


def repair(state: SyllabusState) -> SyllabusState:
    state["attempt"] = int(state.get("attempt", 0)) + 1
    return state


def commit(state: SyllabusState) -> SyllabusState:
    tenant_id, doc_id = state["tenant_id"], state["doc_id"]
    course = state.get("course") or {}
    title = (course.get("title") or state["filename"]).strip()
    code = (course.get("code") or "").strip()

    course_id = store.stable_id(tenant_id, code, title)
    store.upsert_course({
        "course_id": course_id, "tenant_id": tenant_id,
        "code": code, "title": title,
        "term": (course.get("term") or "").strip(),
        "instructor": (course.get("instructor") or "").strip(),
        "source_doc_id": doc_id, "created_at": store.now(),
    })

    written = []
    for i, a in enumerate(state.get("assignments") or []):
        a_title = (a.get("title") or "").strip()
        assignment_id = store.stable_id(tenant_id, course_id, a_title)
        store.upsert_assignment({
            "assignment_id": assignment_id, "tenant_id": tenant_id,
            "course_id": course_id, "title": a_title,
            "kind": (a.get("kind") or "other").strip().lower(),
            "due_date": (a.get("due_date") or "").strip(),
            "description": (a.get("description") or "").strip()[:2000],
            "ordinal": i, "source_doc_id": doc_id, "created_at": store.now(),
        })
        written.append(assignment_id)

    # The syllabus is itself a document of the course.
    store.link_reading({
        "link_id": store.stable_id(doc_id, course_id, ""), "tenant_id": tenant_id,
        "doc_id": doc_id, "course_id": course_id, "assignment_id": "",
        "confidence": 1.0, "rationale": "this is the syllabus for the course",
        "created_at": store.now(),
    })

    state["committed"] = {
        "course_id": course_id, "course_title": title, "assignments": len(written),
    }
    return state


def skip(state: SyllabusState) -> SyllabusState:
    state["committed"] = {}
    return state


def build_syllabus_graph():
    g = StateGraph(SyllabusState)
    g.add_node("detect", detect)
    g.add_node("extract", extract)
    g.add_node("validate", validate)
    g.add_node("repair", repair)
    g.add_node("commit", commit)
    g.add_node("skip", skip)
    g.add_edge(START, "detect")
    g.add_conditional_edges("detect", is_syllabus, {"extract": "extract", "skip": "skip"})
    g.add_edge("extract", "validate")
    g.add_conditional_edges("validate", after_validate,
                            {"commit": "commit", "repair": "repair", "skip": "skip"})
    g.add_edge("repair", "extract")
    g.add_edge("commit", END)
    g.add_edge("skip", END)
    return g.compile()


SYLLABUS = build_syllabus_graph()


async def read_syllabus(tenant_id: str, doc_id: str, filename: str, text: str) -> dict:
    final = await SYLLABUS.ainvoke(
        {"tenant_id": tenant_id, "doc_id": doc_id, "filename": filename, "text": text},
        {"recursion_limit": 40},
    )
    return final.get("committed") or {}


# --- filing graph ------------------------------------------------------------

class FileState(TypedDict, total=False):
    tenant_id: str
    doc_id: str
    filename: str
    sample: str
    candidates: list[Any]
    choice: dict
    filed: dict


async def candidates(state: FileState) -> FileState:
    """Shortlist by embedding rather than handing the model every assignment a
    student has, which does not survive a full term."""
    rows = store.list_assignments(state["tenant_id"])
    if not rows:
        state["candidates"] = []
        return state

    labels = [f"{r['title']}. {r.get('description', '')[:200]}" for r in rows]
    embedder = get_embedder()
    vectors = await embedder.embed(labels)
    query = (await embedder.embed(
        [f"{state['filename']}. {state['sample'][:1200]}"], is_query=True))[0]

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    ranked = sorted(zip(rows, vectors), key=lambda pair: -dot(query, pair[1]))
    state["candidates"] = [r for r, _ in ranked[:6]]
    return state


async def adjudicate(state: FileState) -> FileState:
    rows = state.get("candidates") or []
    if not rows:
        state["choice"] = {}
        return state

    listing = "\n".join(
        f'{i + 1}. {r["title"]} (due {r["due_date"] or "no date"})' for i, r in enumerate(rows)
    )
    reply = await _complete(
        "A student uploaded a reading. Decide which piece of coursework it "
        "belongs to, or none of them.\n\n"
        f"Reading: {state['filename']}\n"
        f"Opening text: {state['sample'][:1500]}\n\n"
        f"Coursework:\n{listing}\n\n"
        'Return JSON only: {"choice": <number or 0 for none>, '
        '"confidence": 0.0-1.0, "rationale": "one sentence"}. '
        "Choose 0 unless the reading is clearly for that specific item.",
        max_tokens=250,
    )
    try:
        state["choice"] = _json_object(reply)
    except Exception:
        state["choice"] = {}
    return state


def file_it(state: FileState) -> FileState:
    rows = state.get("candidates") or []
    choice = state.get("choice") or {}
    try:
        index = int(choice.get("choice", 0))
        confidence = float(choice.get("confidence", 0.0))
    except (TypeError, ValueError):
        index, confidence = 0, 0.0

    if not (1 <= index <= len(rows)) or confidence < config.LINK_MIN_CONFIDENCE:
        state["filed"] = {}
        return state

    target = rows[index - 1]
    store.link_reading({
        "link_id": store.stable_id(state["doc_id"], target["course_id"], target["assignment_id"]),
        "tenant_id": state["tenant_id"], "doc_id": state["doc_id"],
        "course_id": target["course_id"], "assignment_id": target["assignment_id"],
        "confidence": confidence,
        "rationale": str(choice.get("rationale", ""))[:400],
        "created_at": store.now(),
    })
    state["filed"] = {
        "assignment_id": target["assignment_id"], "assignment_title": target["title"],
        "course_id": target["course_id"], "confidence": confidence,
    }
    return state


def build_file_graph():
    g = StateGraph(FileState)
    g.add_node("candidates", candidates)
    g.add_node("adjudicate", adjudicate)
    g.add_node("file", file_it)
    g.add_edge(START, "candidates")
    g.add_edge("candidates", "adjudicate")
    g.add_edge("adjudicate", "file")
    g.add_edge("file", END)
    return g.compile()


FILER = build_file_graph()


async def file_reading(tenant_id: str, doc_id: str, filename: str, sample: str) -> dict:
    final = await FILER.ainvoke(
        {"tenant_id": tenant_id, "doc_id": doc_id, "filename": filename, "sample": sample},
        {"recursion_limit": 20},
    )
    return final.get("filed") or {}
