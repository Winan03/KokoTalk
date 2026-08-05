"""Servicio STT: local (faster-whisper) o nube (Groq API).

- Si GROQ_API_KEY está definida, usa Groq whisper-large-v3-turbo: preciso y
  ultrarrápido (tier gratuito). 
- Si no, cae a faster-whisper local (modelo small int8).

Estrategia de idioma (local): primer turno auto-detección, luego fijo.
"""
import logging
import threading

import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_model = None
_detected_language: str | None = None


def _get_model():
    """Carga el modelo local faster-whisper (solo si no hay Groq)."""
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel

            logger.info("Cargando faster-whisper (modelo small, int8)...")
            _model = WhisperModel(
                "small",
                device="cpu",
                compute_type="int8",
                cpu_threads=settings.WHISPER_THREADS,
            )
            logger.info("faster-whisper listo")
    return _model


def _normalize(audio: np.ndarray) -> np.ndarray:
    """Normaliza el pico del audio a ~0.9 para que Whisper oiga bien."""
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 1e-6:
        return audio
    return audio * (0.9 / peak)


def _detect_language(audio: np.ndarray) -> str:
    global _detected_language
    model = _get_model()
    try:
        _segments, info = model.transcribe(
            audio, beam_size=5, language=None, condition_on_previous_text=False
        )
        list(_segments)
        lang = info.language or "en"
    except Exception as exc:  # noqa: BLE001
        lang = "en"
    _detected_language = lang
    logger.info("Idioma detectado (local): %s", lang)
    return lang


def pcm16_to_float32(pcm16: bytes) -> np.ndarray:
    samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
    return samples


def _transcribe_groq(pcm16: bytes, detect_first: bool) -> str:
    """Transcribe vía Groq API (whisper-large-v3-turbo)."""
    import io

    from groq import Groq

    client = Groq(api_key=settings.GROQ_API_KEY)
    # PCM16 16kHz mono -> WAV (Groq acepta wav)
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm16)
    buf.seek(0)

    transcription = client.audio.transcriptions.create(
        file=("audio.wav", buf, "audio/wav"),
        model="whisper-large-v3-turbo",
        response_format="json",
        temperature=0.0,
        prompt="Bilingual English-Spanish conversation for English practice. Transcribe English and Spanish speech accurately.",
    )
    text = (transcription.text or "").strip()
    logger.info("Groq STT: %.120s", text)
    return text


def transcribe(pcm16: bytes, detect_first: bool = False) -> str:
    """Transcribe audio PCM16 16kHz mono.

    Usa Groq si hay API key; si no, faster-whisper local.
    """
    if settings.GROQ_API_KEY:
        try:
            return _transcribe_groq(pcm16, detect_first)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Groq STT falló, usando local: %s", exc)

    model = _get_model()
    audio = pcm16_to_float32(pcm16)
    if audio.size == 0:
        return ""

    if detect_first:
        _detect_language(audio)

    audio = _normalize(audio)
    lang = _detected_language or "en"
    segments, _info = model.transcribe(
        audio,
        language=lang,
        beam_size=5,
        vad_filter=True,
        vad_parameters=dict(min_speech_duration_ms=250),
        condition_on_previous_text=False,
        no_speech_threshold=0.6,
        logprob_threshold=-1.0,
        compression_ratio_threshold=2.4,
    )
    text = " ".join(seg.text.strip() for seg in segments).strip()
    return text
