"""Verifica code-switching: el usuario habla español -> el tutor responde bilingüe.

El STT transcribe el español fonéticamente ("yo quiero..." -> "yo Quiro...");
el detector lo marca como español y el tutor debe explicar en español + dar
el ejemplo en inglés.
"""
import asyncio
import json
import sys
import urllib.request
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import websockets

from app.services import tts_service

BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"


def http(method, path, body=None, token=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req) as resp:
        return resp.status, json.loads(resp.read().decode())


async def synth_es() -> bytes:
    parts = []
    async for pcm, _ in tts_service.stream_speech(
        "yo quiero practicar una entrevista por favor", voice="af_heart"
    ):
        parts.append(np.frombuffer(pcm, dtype=np.int16))
    return np.concatenate(parts).astype(np.int16).tobytes()


async def main():
    email = f"cs-{datetime.utcnow().strftime('%H%M%S')}@example.com"
    _, b = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = b["token"]
    audio = await synth_es()

    async with websockets.connect(
        f"{WS_BASE}/ws/session/free_chat?token={token}",
        max_size=10 * 1024 * 1024,  # permitir frames de audio TTS grandes
    ) as ws:
        for i in range(0, len(audio), 16000):  # chunks de 1s
            await ws.send(audio[i : i + 16000])
        await ws.send(json.dumps({"type": "audio_end"}))

        transcript = None
        tutor = []
        idle = 0
        while True:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=10)
            except asyncio.TimeoutError:
                idle += 1
                if idle >= 6:
                    break
                continue
            idle = 0
            if isinstance(msg, str):
                data = json.loads(msg)
                if data.get("type") == "transcript_final":
                    transcript = data["text"]
                elif data.get("type") == "tutor_text_chunk":
                    tutor.append(data.get("text", ""))
                elif data.get("type") == "error":
                    print(f"  error: {data['message']}")
        await ws.send(json.dumps({"type": "session_end"}))

    full_tutor = "".join(tutor)
    print(f"[STT] {transcript}")
    print(f"[TUTOR] {full_tutor[:200]}")

    # El tutor debe incluir español (scaffolding) para un turno en español.
    es_chars = sum(1 for c in full_tutor if c in "áéíóúñ¿¡")
    has_spanish = es_chars > 2 or any(
        w in full_tutor.lower()
        for w in ["quieres", "practicar", "puedes", "decir", "español", "en inglés", "en ingles"]
    )
    ok = has_spanish and transcript and "[BLANK_AUDIO]" not in (transcript or "").upper()
    print(f"  Detección español en respuesta: {has_spanish} ({es_chars} chars acentuados)")
    print("\n" + ("RESULTADO: OK (tutor respondió bilingüe)" if ok else "RESULTADO: FALLO (tutor en inglés puro)"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
