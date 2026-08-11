"""Embedding behind one interface so the backend is a config choice.

Fails closed. A silently-zero vector would index a document that can never be
retrieved, which looks like success until a student asks a question.
"""
from __future__ import annotations

import asyncio

import httpx

from . import config


class EmbedderDown(Exception):
    pass


class Embedder:
    dim = config.EMBED_DIM

    async def embed(self, texts: list[str], *, is_query: bool = False) -> list[list[float]]:
        raise NotImplementedError


class VoyageEmbedder(Embedder):
    URL = "https://api.voyageai.com/v1/embeddings"

    def __init__(self):
        self.key = config.voyage_key()
        if not self.key:
            raise EmbedderDown("no VOYAGE_API_KEY (checked env and ~/.config/hivemind/voyage.env)")

    async def embed(self, texts: list[str], *, is_query: bool = False) -> list[list[float]]:
        out: list[list[float]] = []
        async with httpx.AsyncClient(timeout=120) as client:
            for i in range(0, len(texts), config.EMBED_BATCH):
                batch = texts[i:i + config.EMBED_BATCH]
                body = {
                    "model": config.EMBED_MODEL,
                    "input": batch,
                    "input_type": "query" if is_query else "document",
                    "output_dimension": config.EMBED_DIM,
                }
                r = await client.post(
                    self.URL, json=body,
                    headers={"Authorization": f"Bearer {self.key}"},
                )
                if r.status_code != 200:
                    raise EmbedderDown(f"voyage {r.status_code}: {r.text[:200]}")
                vectors = [d["embedding"] for d in r.json()["data"]]
                for v in vectors:
                    if len(v) != config.EMBED_DIM:
                        raise EmbedderDown(f"dim {len(v)}, expected {config.EMBED_DIM}")
                out.extend(vectors)
                # Be a good citizen on a shared key.
                if i + config.EMBED_BATCH < len(texts):
                    await asyncio.sleep(0.05)
        return out


class LocalEmbedder(Embedder):
    """OpenAI-compatible endpoint, e.g. qwen3-embedding-8b on :8002. Only usable
    when the GPU has room beside the serving model."""

    async def embed(self, texts: list[str], *, is_query: bool = False) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=120) as client:
            try:
                r = await client.post(
                    config.LOCAL_EMBED_URL,
                    json={"model": config.EMBED_MODEL, "input": texts},
                )
            except httpx.HTTPError as exc:
                raise EmbedderDown(f"local embedder unreachable: {exc}") from exc
        if r.status_code != 200:
            raise EmbedderDown(f"local embedder {r.status_code}: {r.text[:200]}")
        vectors = [d["embedding"] for d in r.json()["data"]]
        for v in vectors:
            if len(v) != config.EMBED_DIM:
                raise EmbedderDown(f"dim {len(v)}, expected {config.EMBED_DIM}")
        return vectors


_BACKENDS = {"voyage": VoyageEmbedder, "local": LocalEmbedder}
_instance: Embedder | None = None


def get_embedder() -> Embedder:
    global _instance
    if _instance is None:
        try:
            _instance = _BACKENDS[config.EMBED_BACKEND]()
        except KeyError:
            raise EmbedderDown(f"unknown backend {config.EMBED_BACKEND!r}")
    return _instance
