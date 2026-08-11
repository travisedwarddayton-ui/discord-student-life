"""Chunking. Parameterised rather than fixed, because the ingest graph tunes
these values when verification fails and re-runs this step.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .extract import Page

# Split on sentence enders and on blank lines, keeping the delimiter attached to
# the preceding sentence so joins never lose punctuation.
_SPLIT = re.compile(r"(?<=[.!?])\s+|\n{2,}")


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    page: int
    text: str

    def id_for(self, doc_id: str) -> str:
        h = hashlib.sha256(f"{doc_id}:{self.ordinal}:{self.text}".encode()).hexdigest()
        return h[:32]


def split_pages(pages: list[Page], size: int, overlap: int, min_chars: int) -> list[Chunk]:
    """Pack sentences into ~size-character windows without crossing a page
    boundary, so every chunk keeps exactly one page number.

    Overlap repeats the tail of the previous window, which is what keeps an
    answer whole when the sentence that matters straddles a boundary.
    """
    chunks: list[Chunk] = []
    ordinal = 0

    for page in pages:
        if not page.text.strip():
            continue
        sentences = [s.strip() for s in _SPLIT.split(page.text) if s.strip()]
        window: list[str] = []
        length = 0

        def flush():
            nonlocal window, length, ordinal
            if not window:
                return
            text = " ".join(window).strip()
            if text:
                chunks.append(Chunk(ordinal, page.number, text))
                ordinal += 1
            # Seed the next window with the overlap tail.
            tail, taken = [], 0
            for s in reversed(window):
                if taken >= overlap:
                    break
                tail.insert(0, s)
                taken += len(s) + 1
            window = tail
            length = sum(len(s) + 1 for s in tail)

        for sentence in sentences:
            # A single sentence longer than the window gets hard-split; better a
            # blunt cut than one chunk swallowing a whole page.
            if len(sentence) > size:
                flush()
                for i in range(0, len(sentence), size):
                    chunks.append(Chunk(ordinal, page.number, sentence[i:i + size]))
                    ordinal += 1
                window, length = [], 0
                continue
            if length + len(sentence) + 1 > size:
                flush()
            window.append(sentence)
            length += len(sentence) + 1

        if window:
            text = " ".join(window).strip()
            if text:
                chunks.append(Chunk(ordinal, page.number, text))
                ordinal += 1

    # Drop slivers, but never return nothing at all for a document that had text.
    kept = [c for c in chunks if len(c.text) >= min_chars]
    if not kept and chunks:
        kept = chunks
    return [Chunk(i, c.page, c.text) for i, c in enumerate(kept)]
