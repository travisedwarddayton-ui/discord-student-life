"""Optical character recognition, for material that arrives as pixels.

A photograph of a page and a scanned PDF are the same problem: characters that
are picture rather than text. `extract.py` returns nothing for both, and
`assess` rejects them, which is right when nothing can be done and wrong the
moment a camera is a supported input.

Recognition is kept out of `extract.py` on purpose. It is an order of magnitude
slower, it is lossy in a way a text layer is not, and it deserves its own node
in the ingest graph with its own gate rather than hiding inside a format
handler that the caller believes is cheap.

Rasterising is a registry for the same reason extraction is: supporting a new
camera format is a registration, never an edit to the caller.

Everything runs locally, on this box. No image is sent to a third party.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from . import config
from .extract import Page, normalise


class OcrUnavailable(Exception):
    """Raised when recognition cannot be attempted at all, which is a different
    outcome from attempting it and finding no text."""


# source bytes -> one PNG per page, in page order
Rasteriser = Callable[[bytes], list[bytes]]
_RASTER: dict[str, Rasteriser] = {}


def rasterises(*mimes: str):
    def deco(fn: Rasteriser) -> Rasteriser:
        for mime in mimes:
            _RASTER[mime] = fn
        return fn
    return deco


def _run(cmd: list[str], stdin: bytes | None = None, timeout: int | None = None) -> bytes:
    proc = subprocess.run(
        cmd, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=timeout or config.OCR_TIMEOUT,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()[:300]
        raise OcrUnavailable(f"{cmd[0]} exited {proc.returncode}: {detail}")
    return proc.stdout


@rasterises("image/png")
def _png(data: bytes) -> list[bytes]:
    return [data]


@rasterises("image/jpeg", "image/webp", "image/heic", "image/heif", "image/tiff")
def _via_magick(data: bytes) -> list[bytes]:
    """One conversion path for every camera format. HEIC matters most: it is
    what an iPhone produces by default, and tesseract cannot read it."""
    if not shutil.which(config.MAGICK_BIN):
        raise OcrUnavailable(f"{config.MAGICK_BIN} is not installed")
    return [_run([config.MAGICK_BIN, "-", "-auto-orient", "png:-"], stdin=data)]


@rasterises("application/pdf")
def _pdf(data: bytes) -> list[bytes]:
    """A PDF with no text layer is a stack of photographs in a wrapper."""
    if not shutil.which("pdftoppm"):
        raise OcrUnavailable("pdftoppm (poppler-utils) is not installed")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        _run([
            "pdftoppm", "-png", "-r", str(config.OCR_DPI),
            "-l", str(config.OCR_MAX_PAGES), str(src), str(Path(tmp) / "page"),
        ], timeout=config.OCR_TIMEOUT * 2)
        # pdftoppm zero-pads the page number, so lexical order is page order.
        return [p.read_bytes() for p in sorted(Path(tmp).glob("page-*.png"))]


def available(mime: str) -> bool:
    """Whether recognition is worth attempting. Checked before the graph routes
    to the ocr node, so an unsupported format fails with the honest reason
    rather than with an OCR error."""
    return mime in _RASTER and bool(shutil.which(config.TESSERACT_BIN))


def _recognise(png: bytes) -> str:
    out = _run([
        config.TESSERACT_BIN, "stdin", "stdout",
        "-l", config.OCR_LANGS, "--psm", str(config.OCR_PSM),
    ], stdin=png)
    return normalise(out.decode("utf-8", errors="replace"))


def run(mime: str, data: bytes) -> list[Page]:
    """Recognise every page. Page numbering matches the source, so a citation
    from a photographed book still says which page it came from."""
    if not available(mime):
        raise OcrUnavailable(f"no recognition path for {mime}")
    images = _RASTER[mime](data)[:config.OCR_MAX_PAGES]
    if not images:
        raise OcrUnavailable("rasterising produced no pages")
    return [Page(i, _recognise(img)) for i, img in enumerate(images, start=1)]
