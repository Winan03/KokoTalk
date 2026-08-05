"""Prueba de humo aislada: Kokoro (TTS) -> Whisper (STT) -> texto.

Sintetiza una frase en inglés con la voz configurada, la transcribe con
whisper.cpp y compara. Valida que ambos modelos locales funcionan sin
llamadas externas (excepto Ollama, probado aparte).
"""
import asyncio

import numpy as np

from app.services import stt_service, tts_service

PHRASE = "Hello, my name is Juan and I am looking for a job."


async def main():
    print("== TTS: Kokoro ==")
    pcm_parts = []
    sr = None
    async for pcm, sample_rate in tts_service.stream_speech(PHRASE, voice="af_heart"):
        pcm_parts.append(np.frombuffer(pcm, dtype=np.int16))
        sr = sample_rate
    audio = np.concatenate(pcm_parts)
    print(f"Audio sintetizado: {len(audio)} samples @ {sr}Hz ({len(audio)/sr:.2f}s)")

    print("\n== STT: Whisper ==")
    text = stt_service.transcribe(audio.astype(np.int16).tobytes())
    print(f"Frase original : {PHRASE}")
    print(f"Transcripción  : {text}")

    norm = lambda s: "".join(c.lower() for c in s if c.isalnum())
    if norm(text) == norm(PHRASE):
        print("\nRESULTADO: OK (transcripción exacta)")
    else:
        print("\nRESULTADO: ADVERTENCIA (diferencias, revisar acento)")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
