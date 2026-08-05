"""Estimación del nivel CEFR desde el primer turno del usuario (SPEC 11.1).

Analiza el léxico, la complejidad sintáctica y los errores con el LLM y devuelve
un nivel A1-C2. Se invoca tras el primer turno de cada sesión y actualiza
User.cefr_level.
"""
import json
import logging
import re

from app.models import CEFRLevel
from app.services.llm_service import llm_service

logger = logging.getLogger(__name__)

_VALID_LEVELS = {lvl.value for lvl in CEFRLevel}

_PROMPT = """You are an English proficiency assessor. Based on the student's
transcript below, estimate their CEFR level (A1, A2, B1, B2, C1 or C2).

Consider: vocabulary range, grammatical accuracy, sentence complexity, and fluency.

Respond ONLY with a JSON object: {"cefr_level": "B1"}
No markdown, no commentary.

Student's first utterance:
---TRANSCRIPT---
{{TRANSCRIPT}}
---END---
"""


async def estimate_level(text: str) -> CEFRLevel | None:
    """Estima el nivel CEFR del texto del usuario. Devuelve None si no se puede."""
    if not text.strip():
        return None

    prompt = _PROMPT.replace("{{TRANSCRIPT}}", text)
    chunks: list[str] = []
    async for token in llm_service.stream_chat([{"role": "user", "content": prompt}]):
        chunks.append(token)
    raw = "".join(chunks).strip()
    if not raw:
        return None

    try:
        match = re.search(r'"(A1|A2|B1|B2|C1|C2)"', raw, re.IGNORECASE)
        if match:
            return CEFRLevel(match.group(1).upper())
        data = json.loads(raw)
        level = str(data.get("cefr_level", "")).upper()
        if level in _VALID_LEVELS:
            return CEFRLevel(level)
    except (json.JSONDecodeError, AttributeError):
        pass
    except Exception:  # noqa: BLE001
        logger.warning("Estimación de nivel falló: %.200s", raw)
    return None
