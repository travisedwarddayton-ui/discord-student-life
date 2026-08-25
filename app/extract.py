"""Text extraction, dispatched through a registry rather than a chain of
if-mime-equals branches, so adding a format is a registration and never an edit
to the caller.

Every extractor returns Page records, not one flat string: page provenance is
what lets an answer cite "p. 4" instead of gesturing at the whole file.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Page:
    number: int      # 1-indexed; 1 for formats with no pagination
    text: str


class UnsupportedType(Exception):
    """Kept for callers that still distinguish it. Nothing raises it now."""


Extractor = Callable[[bytes], list[Page]]
_REGISTRY: dict[str, Extractor] = {}
_EXT_ALIASES: dict[str, str] = {}


def register(mime: str, *extensions: str):
    def deco(fn: Extractor) -> Extractor:
        _REGISTRY[mime] = fn
        for ext in extensions:
            _EXT_ALIASES[ext.lower().lstrip(".")] = mime
        return fn
    return deco


def supported() -> list[str]:
    return sorted(_EXT_ALIASES)


UNKNOWN = "application/octet-stream"


def resolve(mime: str | None, filename: str) -> str:
    """Filename extension wins over the browser-supplied MIME type, which is
    routinely wrong or empty for drag-and-drop.

    Nothing is refused. A room where someone drops a file and gets a 415 is a
    room where people stop dropping files, so an unrecognised type falls
    through to a handler that tries to read it as text and says so honestly
    when it cannot. The document still lands on the shelf, labelled.
    """
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in _EXT_ALIASES:
        return _EXT_ALIASES[ext]
    if mime in _REGISTRY:
        return mime
    return UNKNOWN


def extract(mime: str, data: bytes) -> list[Page]:
    return _REGISTRY[mime](data)


_WS = re.compile(r"[ \t ]+")
_BREAKS = re.compile(r"\n{3,}")
# Words split across a line break by hyphenation in PDF text layers.
_DEHYPHEN = re.compile(r"(\w)-\n(\w)")


def normalise(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _DEHYPHEN.sub(r"\1\2", text)
    text = _WS.sub(" ", text)
    return _BREAKS.sub("\n\n", text).strip()


@register("application/pdf", "pdf")
def _pdf(data: bytes) -> list[Page]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    out = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            raw = page.extract_text() or ""
        except Exception:
            raw = ""
        out.append(Page(i, normalise(raw)))
    return out


@register("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx")
def _docx(data: bytes) -> list[Page]:
    import docx

    doc = docx.Document(io.BytesIO(data))
    body = "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
    return [Page(1, normalise(body))]


@register("text/plain", "txt", "md", "markdown")
def _text(data: bytes) -> list[Page]:
    return [Page(1, normalise(data.decode("utf-8", errors="replace")))]


@register("text/html", "html", "htm")
def _html(data: bytes) -> list[Page]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data.decode("utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    return [Page(1, normalise(soup.get_text("\n")))]


@register("image/jpeg", "jpg", "jpeg")
@register("image/png", "png")
@register("image/webp", "webp")
@register("image/heic", "heic", "heif")
@register("image/tiff", "tif", "tiff")
def _image(data: bytes) -> list[Page]:
    """A photograph has no text layer by definition. Returning one empty page
    rather than raising lets `assess` reach its own verdict and the graph route
    to recognition, which is where the text actually comes from."""
    return [Page(1, "")]


# How much of an unknown file to sniff, and how much of that has to look like
# text before it is treated as text rather than as a binary blob.
_SNIFF_BYTES = 8192
_TEXT_RATIO = 0.90


@register(UNKNOWN)
def _unknown(data: bytes) -> list[Page]:
    """Last resort for a file type nobody registered.

    Plenty of useful things are text wearing an unfamiliar extension: notes,
    logs, source, csv, subtitles, exports. Those should read. A genuine binary
    should not be mangled into noise, so it returns nothing and lets `assess`
    say plainly that there is no readable text in it.
    """
    sample = data[:_SNIFF_BYTES]
    if not sample:
        return [Page(1, "")]
    if b"\x00" in sample:                     # a null byte is not prose
        return [Page(1, "")]
    text = data.decode("utf-8", errors="replace")
    printable = sum(1 for ch in text[:_SNIFF_BYTES] if ch.isprintable() or ch in "\n\r\t")
    if printable / max(len(text[:_SNIFF_BYTES]), 1) < _TEXT_RATIO:
        return [Page(1, "")]
    return [Page(1, normalise(text))]
