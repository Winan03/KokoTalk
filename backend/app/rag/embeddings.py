"""Función de embeddings para ChromaDB usando Ollama (nomic-embed-text)."""
import logging
from typing import Sequence

import chromadb
import requests

from app.config import settings

logger = logging.getLogger(__name__)


class OllamaEmbeddingFunction(chromadb.api.types.EmbeddingFunction):
    """Genera embeddings vía la API /api/embeddings de Ollama (local)."""

    def __call__(self, input: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in input:
            resp = requests.post(
                f"{settings.OLLAMA_HOST}/api/embeddings",
                json={"model": settings.EMBEDDING_MODEL, "prompt": text},
                timeout=30,
            )
            resp.raise_for_status()
            vectors.append(resp.json()["embedding"])
        return vectors
