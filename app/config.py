"""Service settings. Everything that varies between environments lives here so
no module below reaches for os.environ on its own.
"""
from __future__ import annotations

import os
import pathlib

# --- lakehouse ---------------------------------------------------------------
# HARD RULE: there is exactly one lakehouse on this box. Never mint another root.
LAKEHOUSE_ROOT = pathlib.Path("/mnt/projects/Deathstar-Lakehouse")
TENANT = os.environ.get("ACC_TENANT", "Accelerator")
LANCE_DIR = LAKEHOUSE_ROOT / "lance" / TENANT
STAGING_DIR = LAKEHOUSE_ROOT / "staging" / TENANT

T_DOCUMENTS = "acc_documents"
T_CHUNKS = "acc_chunks"
T_JOBS = "acc_jobs"
T_CATALOG = "acc_catalog"
# Course structure, mirroring LMSCourse -> LMSAssignment -> LMSResource from the
# Accelerator's LMS-synced model. Here it is derived from an uploaded syllabus
# rather than pulled from Populi/Brightspace.
T_COURSES = "acc_courses"
T_ASSIGNMENTS = "acc_assignments"
T_LINKS = "acc_reading_links"
# What the class said about the work. Durable, unlike anything in classroom.py.
T_POSTS = "acc_posts"
# The knowledge graph the room builds out of what it uploaded.
T_NODES = "acc_nodes"
T_EDGES = "acc_edges"
# Tombstones: which passages have already been read into the graph, so a
# re-run skips them instead of paying for them again.
T_KG_RUNS = "acc_kg_runs"
# The certification pathway: what the room is working towards, read out of an
# uploaded exam guide and never out of anything this service knows already.
T_PATHWAY = "acc_pathway"
T_OBJECTIVES = "acc_objectives"
T_QUESTS = "acc_quests"
T_QUEST_RUNS = "acc_quest_runs"
# The reasoning chain: the guide's own classification schemes, and where each
# option of each question sits on them.
T_AXES = "acc_axes"
T_LABELS = "acc_labels"
# Where attention actually went. The one thing the room was throwing away.
T_ATTENTION = "acc_attention"

# Confidence below which a reading is left unfiled rather than guessed into an
# assignment. Filing a reading under the wrong week is worse than not filing it.
LINK_MIN_CONFIDENCE = float(os.environ.get("ACC_LINK_MIN_CONFIDENCE", "0.55"))

# --- embedding ---------------------------------------------------------------
# voyage-3-large @ 2048 matches the dim the Apostles lakehouse migration settled
# on, so corpora stay comparable across the app family. The local
# qwen3-embedding-8b (4096d, :8002) is the alternative, but the 4090 is fully
# committed to serving qwen3-30b, so loading it would evict the answering model.
EMBED_BACKEND = os.environ.get("ACC_EMBED_BACKEND", "voyage")
EMBED_MODEL = os.environ.get("ACC_EMBED_MODEL", "voyage-3-large")
EMBED_DIM = int(os.environ.get("ACC_EMBED_DIM", "2048"))
EMBED_BATCH = int(os.environ.get("ACC_EMBED_BATCH", "64"))
VOYAGE_ENV = pathlib.Path.home() / ".config/hivemind/voyage.env"
LOCAL_EMBED_URL = os.environ.get("ACC_LOCAL_EMBED_URL", "http://localhost:8002/v1/embeddings")

# --- generation --------------------------------------------------------------
# Serving inference stays on the GPU.
LLM_URL = os.environ.get("ACC_LLM_URL", "http://localhost:8000/v1/chat/completions")
# Both ids on :8000 resolve to cyankiwi/Qwen3.8-27B-AWQ-INT4. The older
# "qwen3-30b" alias names a model that is no longer what is being served.
LLM_MODEL = os.environ.get("ACC_LLM_MODEL", "qwen3.8-27b")
# The served context. Every prompt in this service is sized against it rather
# than discovered by truncation at runtime.
LLM_CONTEXT = int(os.environ.get("ACC_LLM_CONTEXT", "24576"))
# Qwen 3.8 reasons before answering and charges that reasoning against
# max_tokens, which arrives as a null content rather than as an error. The
# convention that turns it off is a /no_think line at the top of the prompt,
# the same one app/qwen.py uses in the NYU app.
NO_THINK = "/no_think"

# --- ingest graph budgets ----------------------------------------------------
CHUNK_CHARS = int(os.environ.get("ACC_CHUNK_CHARS", "1400"))
CHUNK_OVERLAP = int(os.environ.get("ACC_CHUNK_OVERLAP", "200"))
MIN_CHUNK_CHARS = 400
MAX_REFINE_ATTEMPTS = int(os.environ.get("ACC_MAX_REFINE", "2"))
VERIFY_PROBES = int(os.environ.get("ACC_VERIFY_PROBES", "3"))
VERIFY_THRESHOLD = float(os.environ.get("ACC_VERIFY_THRESHOLD", "0.67"))
# The served model reasons before it answers, and that reasoning is charged
# against max_tokens. At 400 the probe was truncated mid-thought and came back
# with a null content, which disabled verification without failing anything.
VERIFY_MAX_TOKENS = int(os.environ.get("ACC_VERIFY_MAX_TOKENS", "1200"))
ANSWER_MAX_TOKENS = int(os.environ.get("ACC_ANSWER_MAX_TOKENS", "1400"))
# Extraction quality gate: below this many characters per page a PDF is almost
# certainly a scan, and chunking it would index noise.
MIN_CHARS_PER_PAGE = int(os.environ.get("ACC_MIN_CHARS_PER_PAGE", "120"))

# --- ocr ---------------------------------------------------------------------
# Recognition runs locally through tesseract. Nothing is sent to a vision API.
# lat and grc are installed alongside eng because the corpora this serves are
# routinely not in English.
OCR_LANGS = os.environ.get("ACC_OCR_LANGS", "eng")
OCR_PSM = int(os.environ.get("ACC_OCR_PSM", "3"))          # 3 = full automatic page segmentation
OCR_DPI = int(os.environ.get("ACC_OCR_DPI", "200"))        # rasterising a scanned PDF
OCR_TIMEOUT = int(os.environ.get("ACC_OCR_TIMEOUT", "120"))
# A phone photographing a book produces a handful of pages, not five hundred.
# The ceiling is what stops one upload occupying the box.
OCR_MAX_PAGES = int(os.environ.get("ACC_OCR_MAX_PAGES", "40"))
TESSERACT_BIN = os.environ.get("ACC_TESSERACT_BIN", "tesseract")
MAGICK_BIN = os.environ.get("ACC_MAGICK_BIN", "convert")

# --- knowledge graph ---------------------------------------------------------
# Extraction is many model calls per document on a card that is also answering
# questions, so the passage budget is the difference between a minute and an
# afternoon. Passages are sampled evenly across the document rather than taken
# from the front, so the graph reflects the whole thing.
KG_PASSAGE_BUDGET = int(os.environ.get("ACC_KG_PASSAGES", "24"))
# Cosine on the embedded definition, above which two entities are put to the
# model as a possible merge. The source research settled on 0.70, but that was
# tuned for a different embedding model and does not transfer: measured over
# 1,431 distinct pairs from voyage-3-large on short definitions, the median is
# 0.669 and 29% of pairs already clear 0.70, so that threshold proposes a merge
# for almost everything and spends a model call rejecting it. p99 is 0.900.
# The threshold's job is to keep the call budget sane; the model does the
# deciding, and it still refuses close-looking pairs like "phone" and "laptop"
# at 0.918.
KG_MERGE_COSINE = float(os.environ.get("ACC_KG_MERGE_COSINE", "0.90"))
KG_MAX_TOKENS = int(os.environ.get("ACC_KG_MAX_TOKENS", "2000"))

# --- certification pathway ---------------------------------------------------
# How much of the guide to read per pass, and how many quests to write per
# objective. Both are budgets against one shared card, not quality settings.
CERT_GUIDE_CHARS = int(os.environ.get("ACC_CERT_GUIDE_CHARS", "1400"))
CERT_QUESTS_PER_OBJECTIVE = int(os.environ.get("ACC_CERT_QUESTS", "3"))
# A full guide is hundreds of model calls on one shared card, so a run takes a
# bite and stops. Objectives that already have questions are skipped, so
# repeated runs converge on the whole board instead of redoing the front of it.
CERT_DOMAIN_PASSAGES = int(os.environ.get("ACC_CERT_DOMAIN_PASSAGES", "6"))
CERT_OBJECTIVE_BUDGET = int(os.environ.get("ACC_CERT_OBJECTIVE_BUDGET", "6"))
# How many passages of study material each objective draws its questions from.
# The guide says what to know; these are where it is actually explained.
CERT_SOURCES_PER_OBJECTIVE = int(os.environ.get("ACC_CERT_SOURCES", "2"))
# Labelling is axes x options model calls per question, each of them a check
# rather than a generation, so a run takes a bite and stops.
CHAIN_QUEST_BUDGET = int(os.environ.get("ACC_CHAIN_BUDGET", "6"))
# A stretch of reading counts as attention once it has been in front of someone
# this long. Shorter than this is scrolling past, not reading.
ATTENTION_MIN_SECONDS = int(os.environ.get("ACC_ATTENTION_MIN", "3"))

MAX_UPLOAD_BYTES = int(os.environ.get("ACC_MAX_UPLOAD_BYTES", str(40 * 1024 * 1024)))
# How much of a document the stage will hold at once. Big enough that ordinary
# readings arrive whole, small enough that one enormous upload cannot lock up
# everybody's browser.
READER_MAX_CHARS = int(os.environ.get("ACC_READER_MAX_CHARS", str(400_000)))

RETRIEVE_K = int(os.environ.get("ACC_RETRIEVE_K", "8"))

PORT = int(os.environ.get("ACC_PORT", "8151"))

# --- classroom ---------------------------------------------------------------
# A class is a channel. The Discord instance_id changes on every launch, so it
# identifies a session and can never identify the class itself.
CLASSROOM_PREFIX = "classroom"
# A companion capture link is worth exactly one camera, for a short window.
PAIR_TTL_SECONDS = int(os.environ.get("ACC_PAIR_TTL", "300"))
# Frames are relayed, never stored. The cap is what stops a client from using
# the room as a file transfer.
MAX_FRAME_BYTES = int(os.environ.get("ACC_MAX_FRAME_BYTES", str(400 * 1024)))

# --- discord -----------------------------------------------------------------
DISCORD_CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.environ.get("DISCORD_CLIENT_SECRET", "")
# The SDK never navigates here, but Discord still validates the value on both
# the authorize call and the token exchange, and it must be registered under
# OAuth2 -> Redirects in the Developer Portal.
DISCORD_REDIRECT_URI = os.environ.get("DISCORD_REDIRECT_URI", "https://127.0.0.1")


def voyage_key() -> str:
    key = os.environ.get("VOYAGE_API_KEY", "")
    if key:
        return key
    if VOYAGE_ENV.is_file():
        for line in VOYAGE_ENV.read_text().splitlines():
            if line.startswith("VOYAGE_API_KEY="):
                return line.split("=", 1)[1].strip()
    return ""
