"""Embeddings locales con Ollama (gratis, nada sale de la computadora)."""
from __future__ import annotations

import httpx
import numpy as np

from .config import settings


def _prefix(mode: str) -> str:
    # nomic-embed-text funciona mejor con estos prefijos.
    if "nomic" not in settings.embed_model:
        return ""
    return "search_query: " if mode == "query" else "search_document: "


async def embed(texts: list[str], mode: str = "document") -> np.ndarray:
    """Devuelve una matriz (n, dim) de vectores normalizados."""
    prefix = _prefix(mode)
    async with httpx.AsyncClient(timeout=180) as client:
        r = await client.post(
            f"{settings.ollama_url}/api/embed",
            json={"model": settings.embed_model, "input": [prefix + t for t in texts]},
        )
        r.raise_for_status()
    arr = np.asarray(r.json()["embeddings"], dtype=np.float32)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms
