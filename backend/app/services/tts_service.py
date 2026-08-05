"""Servicio TTS: Groq (inglés) + Kokoro (español), streaming por frases.

Híbrido según el idioma de la frase:
- Inglés -> Groq API (canopylabs/orpheus-v1-english): más natural y expresivo.
  Si falla o no hay GROQ_API_KEY, cae a Kokoro en-us.
- Español -> Kokoro lang="es" (Groq no soporta español).

El idioma se detecta con `looks_spanish` (detector de code-switching).
"""
import io
import logging
import threading
from typing import AsyncIterator

import numpy as np

from app.config import settings
from app.services.code_switch import looks_spanish

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_kokoro = None
_groq_client = None


def _get_kokoro():
    """Carga Kokoro-82M una sola vez (lazy, singleton)."""
    global _kokoro
    with _lock:
        if _kokoro is None:
            from kokoro_onnx import Kokoro

            logger.info("Cargando Kokoro-82M...")
            _kokoro = Kokoro(
                model_path=str(settings.KOKORO_MODEL_PATH),
                voices_path=str(settings.KOKORO_VOICES_PATH),
            )
            logger.info("Kokoro-82M listo")
    return _kokoro


def _get_groq():
    """Cliente Groq (lazy). None si no hay API key."""
    global _groq_client
    if not settings.GROQ_API_KEY:
        return None
    with _lock:
        if _groq_client is None:
            from groq import Groq

            _groq_client = Groq(api_key=settings.GROQ_API_KEY)
    return _groq_client


def float32_to_pcm16(audio: np.ndarray) -> bytes:
    """Convierte float32 [-1,1] a PCM16 little-endian."""
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


def pcm16_to_float32(pcm16: bytes) -> np.ndarray:
    return np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0


def _is_spanish(text: str) -> bool:
    return looks_spanish(text)


def _groq_speech(text: str) -> bytes:
    """Sintetiza con Groq Orpheus (inglés). Devuelve PCM16 24kHz."""
    client = _get_groq()
    if client is None:
        raise RuntimeError("GROQ_API_KEY no configurada")
    from groq import Groq

    client: Groq
    response = client.audio.speech.create(
        model="canopylabs/orpheus-v1-english",
        voice=settings.GROQ_TTS_VOICE,
        input=text,
        response_format="wav",
    )
    wav_bytes = response.content
    import wave

    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        nch = w.getnchannels()
        sw = w.getsampwidth()
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16)
    if nch > 1:
        audio = audio.reshape(-1, nch)[:, 0]
    if sr != 24000:
        # Reesampleo simple a 24kHz (promedio de vecinos) si es necesario.
        ratio = sr / 24000
        idx = (np.arange(int(len(audio) / ratio)) * ratio).astype(int)
        idx = np.clip(idx, 0, len(audio) - 1)
        audio = audio[idx]
    return audio.astype(np.int16).tobytes(), 24000


async def stream_speech(
    text: str,
    voice: str | None = None,
    lang: str | None = None,
) -> AsyncIterator[tuple[bytes, int]]:
    """Sintetiza texto y emite (pcm16_bytes, sample_rate) en streaming.

    Inglés -> Groq (una sola llamada, luego emite el audio completo en chunks);
    Español -> Kokoro streaming por frases.
    """
    is_es = _is_spanish(text) if lang is None else (lang.startswith("es"))
    if is_es:
        voice = "ef_dora"
    else:
        voice = voice or settings.KOKORO_VOICE_DEFAULT

    if not is_es:
        try:
            pcm, sr = await __import__("asyncio").to_thread(_groq_speech, text)
            # Emitir en chunks de ~40ms para mantener el formato de streaming.
            chunk = 2400  # 0.1s a 24kHz
            for i in range(0, len(pcm), chunk):
                yield pcm[i : i + chunk], sr
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("Groq TTS falló, usando Kokoro en-us: %s", exc)

    kokoro = _get_kokoro()
    kokoro_lang = "es" if is_es else "en-us"
    async for audio_part, sample_rate in kokoro.create_stream(
        text, voice=voice, speed=1.0, lang=kokoro_lang
    ):
        yield float32_to_pcm16(audio_part), sample_rate
