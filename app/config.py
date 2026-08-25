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
LLM_MODEL = os.environ.get("ACC_LLM_MODEL", "qwen3-30b")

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

MAX_UPLOAD_BYTES = int(os.environ.get("ACC_MAX_UPLOAD_BYTES", str(40 * 1024 * 1024)))
RETRIEVE_K = int(os.environ.get("ACC_RETRIEVE_K", "8"))

PORT = int(os.environ.get("ACC_PORT", "8151"))

# --- upstream app ------------------------------------------------------------
# The existing server-rendered Accelerator UI. Proxied through app/shim.py so the
# Activity serves the real Course -> Assignment -> Reading screens instead of a
# second implementation. Blank disables the mount.
UPSTREAM_APP = os.environ.get("ACC_UPSTREAM_APP", "http://localhost:8091")

# --- classroom ---------------------------------------------------------------
# A class is a channel. The Discord instance_id changes on every launch, so it
# identifies a session and can never identify the class itself.
CLASSROOM_PREFIX = "classroom"
# What the Activity opens into. The Embedded App SDK reads frame_id and
# instance_id out of the launch URL's query string, and a document navigation
# inside the iframe drops them, after which the SDK never completes its
# handshake and the page hangs with no error. So whichever surface needs the
# SDK has to BE the launch URL rather than a link away from it.
#   app       the proxied course UI, with a link into the room
#   classroom the room itself
ACTIVITY_ROOT = os.environ.get("ACC_ACTIVITY_ROOT", "app")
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
