"""ChromaDB: vector stores del perfil de errores y del material propio.

- Colección `error_profiles`: cada ErrorEntry se indexa como un vector con la
  descripción, ejemplo y corrección (SPEC sección 9).
- Colección `materials`: cada chunk de un PDF/PPTX subido por el usuario
  (SPEC sección 11.3).

Ambas consultas embeben el turno actual del usuario y filtran por user_id.
"""
import logging
import threading

import chromadb

from app.config import settings
from app.rag.embeddings import OllamaEmbeddingFunction

logger = logging.getLogger(__name__)

COLLECTION_ERRORS = "error_profiles"
COLLECTION_MATERIALS = "materials"

_lock = threading.Lock()
_client = None
_collections: dict[str, object] = {}


def _get_client():
    global _client
    if _client is None:
        settings.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=str(settings.CHROMA_DIR),
            settings=chromadb.Settings(anonymized_telemetry=False),
        )
    return _client


def _get_collection(name: str):
    with _lock:
        if name not in _collections:
            collection = _get_client().get_or_create_collection(
                name=name,
                embedding_function=OllamaEmbeddingFunction(),
                metadata={"hnsw:space": "cosine"},
            )
            _collections[name] = collection
            logger.info("ChromaDB colección '%s' lista", name)
        return _collections[name]


# ---------------------------------------------------------------- errores

def upsert_error(error) -> None:
    """Indexa o actualiza un ErrorEntry en el vector store."""
    doc = (
        f"{error.description}. Ejemplo: {error.example_quote} "
        f"-> Corrección: {error.correction}"
    )
    metadata = {
        "user_id": error.user_id,
        "category": error.category.value,
        "description": error.description,
        "correction": error.correction,
        "frequency_count": error.frequency_count,
    }
    _get_collection(COLLECTION_ERRORS).upsert(
        ids=[error.id],
        documents=[doc],
        metadatas=[metadata],
    )


def delete_error(error_id: str) -> None:
    try:
        _get_collection(COLLECTION_ERRORS).delete(ids=[error_id])
    except Exception:  # noqa: BLE001  (id inexistente)
        pass


def query_errors(user_id: str, text: str, n: int | None = None) -> list[dict]:
    """Recupera los errores del usuario más similares al texto dado."""
    if not text.strip():
        return []
    n = n or settings.RAG_MAX_ERRORS
    try:
        result = _get_collection(COLLECTION_ERRORS).query(
            query_texts=[text],
            where={"user_id": user_id},
            n_results=min(n, 10),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Consulta ChromaDB de errores falló: %s", exc)
        return []

    results = []
    for meta in (result.get("metadatas") or [[]])[0]:
        if meta:
            results.append(
                {
                    "category": meta.get("category"),
                    "description": meta.get("description"),
                    "correction": meta.get("correction"),
                    "frequency_count": meta.get("frequency_count", 1),
                }
            )
    return results


# ---------------------------------------------------------------- material

def upsert_material_chunks(material_id: str, user_id: str, chunks: list[str]) -> None:
    """Indexa los chunks de un material en la colección `materials`."""
    if not chunks:
        return
    ids = [f"{material_id}:{i}" for i in range(len(chunks))]
    metadatas = [
        {"user_id": user_id, "material_id": material_id, "chunk": i}
        for i in range(len(chunks))
    ]
    _get_collection(COLLECTION_MATERIALS).upsert(
        ids=ids,
        documents=chunks,
        metadatas=metadatas,
    )


def delete_material(material_id: str) -> None:
    """Elimina todos los vectores de un material."""
    try:
        _get_collection(COLLECTION_MATERIALS).delete(where={"material_id": material_id})
    except Exception:  # noqa: BLE001  (sin vectores)
        pass


def query_materials(user_id: str, text: str, n: int | None = None) -> list[str]:
    """Recupera los chunks de material del usuario más similares al texto."""
    if not text.strip():
        return []
    n = n or settings.RAG_MAX_ERRORS
    try:
        result = _get_collection(COLLECTION_MATERIALS).query(
            query_texts=[text],
            where={"user_id": user_id},
            n_results=min(n, 6),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Consulta ChromaDB de material falló: %s", exc)
        return []

    docs = (result.get("documents") or [[]])[0]
    return [d for d in docs if d]
