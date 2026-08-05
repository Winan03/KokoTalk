"""Detección de errores del usuario usando el LLM (SPEC sección 9).

Al finalizar una sesión, analiza los turnos del usuario y devuelve errores
identificables categorizados. Persiste ErrorEntry en la BD (incrementando
frequency_count si el patrón ya existe para el usuario) y los indexa en ChromaDB.
"""
import json
import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ErrorEntry, ErrorCategory
from app.rag import chroma
from app.services.llm_service import llm_service

logger = logging.getLogger(__name__)

_VALID_CATEGORIES = {c.value for c in ErrorCategory}

_DETECTOR_PROMPT = """You are an expert English tutor analyzing a student's spoken English.

Analyze the student's transcript below and identify their grammatical and
vocabulary errors. For each distinct error pattern, output ONE JSON object.

Rules:
- Only report real, identifiable errors. Do not invent errors.
- Categories allowed: grammar, pronunciation, vocabulary, fluency.
  (Use "fluency" for word-filler/repetition patterns like repeated "ehm",
  "you know", or noticeably repeated words.)
- If there are no clear errors, output an empty array.
- Respond ONLY with a JSON array. No markdown, no commentary.

JSON schema per item:
{
  "category": "grammar|pronunciation|vocabulary|fluency",
  "description": "short explanation of the rule, e.g. 'confunde since/for'",
  "example_quote": "the exact original phrase from the student",
  "correction": "the corrected phrase"
}

Student transcript (each line is one user turn):
---TRANSCRIPT---
{{TRANSCRIPT}}
---END---
"""


def _clean_json(text: str) -> str:
    """Extrae el array JSON de la respuesta del LLM (tolera markdown)."""
    text = text.strip()
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if match:
        return match.group(0)
    return text


async def detect_errors(user_turns: list[str]) -> list[dict]:
    """Devuelve la lista cruda de errores detectados por el LLM."""
    if not user_turns:
        return []

    transcript = "\n".join(f"- {t}" for t in user_turns if t.strip())
    prompt = _DETECTOR_PROMPT.replace("{{TRANSCRIPT}}", transcript)

    chunks: list[str] = []
    async for token in llm_service.stream_chat(
        [{"role": "user", "content": prompt}]
    ):
        chunks.append(token)
    raw = "".join(chunks).strip()

    if not raw:
        return []

    try:
        items = json.loads(_clean_json(raw))
    except json.JSONDecodeError:
        logger.warning("El LLM no devolvió JSON válido: %.200s", raw)
        return []

    if not isinstance(items, list):
        return []

    errors = []
    for item in items:
        if not isinstance(item, dict):
            continue
        category = str(item.get("category", "")).lower()
        if category not in _VALID_CATEGORIES:
            continue
        errors.append(
            {
                "category": category,
                "description": str(item.get("description", "")).strip(),
                "example_quote": str(item.get("example_quote", "")).strip(),
                "correction": str(item.get("correction", "")).strip(),
            }
        )
    return errors


def _pattern_key(category: str, description: str) -> str:
    return f"{category}:{description.lower().strip()}"


def persist_errors(db: Session, user_id: str, session_id: str, errors: list[dict]) -> int:
    """Persiste errores incrementando frequency_count si el patrón ya existe.

    Devuelve el número de ErrorEntry procesados.
    """
    count = 0
    for err in errors:
        key = _pattern_key(err["category"], err["description"])
        existing = db.execute(
            select(ErrorEntry).where(
                ErrorEntry.user_id == user_id,
                ErrorEntry.category == ErrorCategory(err["category"]),
            )
        ).scalars().all()

        matched = None
        for entry in existing:
            if _pattern_key(entry.category.value, entry.description) == key:
                matched = entry
                break

        if matched is not None:
            matched.frequency_count += 1
            matched.example_quote = err["example_quote"]
            matched.correction = err["correction"]
            db.add(matched)
            chroma.upsert_error(matched)
            count += 1
            continue

        entry = ErrorEntry(
            user_id=user_id,
            session_id=session_id,
            category=ErrorCategory(err["category"]),
            description=err["description"],
            example_quote=err["example_quote"],
            correction=err["correction"],
            frequency_count=1,
        )
        db.add(entry)
        db.flush()  # asigna el id
        chroma.upsert_error(entry)
        count += 1

    db.commit()
    return count


async def run_error_analysis(db: Session, user_id: str, session_id: str, user_turns: list[str]) -> int:
    """Flujo completo: detectar + persistir. Devuelve errores procesados."""
    errors = await detect_errors(user_turns)
    return persist_errors(db, user_id, session_id, errors)
