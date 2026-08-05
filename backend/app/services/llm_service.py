"""Servicio LLM tutor vía Ollama (local o cloud), con streaming por token.

- Si OLLAMA_API_KEY está definida, apunta a https://ollama.com (Ollama Cloud)
  y envía el token Bearer. Si no, usa el host local OLLAMA_HOST.
- Lee `message.content` (ignora `message.thinking`, que es metadata interna
  de modelos como gpt-oss).
"""
import json
import logging
from typing import AsyncIterator

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class LLMService:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0))
        if settings.OLLAMA_API_KEY:
            self._headers = {"Authorization": f"Bearer {settings.OLLAMA_API_KEY}"}
        else:
            self._headers = {}

    @property
    def host(self) -> str:
        # Si hay API key, usamos Ollama Cloud; si no, el host local.
        if settings.OLLAMA_API_KEY:
            return "https://ollama.com"
        return settings.OLLAMA_HOST.rstrip("/")

    async def close(self) -> None:
        await self._client.aclose()

    async def stream_chat(
        self,
        messages: list[dict],
    ) -> AsyncIterator[str]:
        """Stream de la respuesta del tutor por fragmentos de texto."""
        payload = {
            "model": settings.OLLAMA_MODEL,
            "messages": messages,
            "stream": True,
            # Respuestas cortas del tutor (2-3 frases) para que el TTS arranque
            # rápido: un LLM que genera 160+ tokens tarda 15-30s en CPU/cloud.
            "options": {"num_predict": 80},
        }
        async with self._client.stream(
            "POST",
            f"{self.host}/api/chat",
            json=payload,
            headers=self._headers,
        ) as resp:
            if resp.status_code != 200:
                body = await resp.aread()
                raise RuntimeError(
                    f"Ollama error {resp.status_code}: {body.decode(errors='replace')[:500]}"
                )
            async for line in resp.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                token = data.get("message", {}).get("content", "")
                if token:
                    yield token


llm_service = LLMService()
