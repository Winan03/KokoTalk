"""Mide la latencia end-to-end real: audio -> primer token del tutor.

Con faster-whisper + Ollama Cloud, la meta es < 2s (sin contar carga inicial).
"""
import asyncio
import json
import sys
import time
import urllib.request
from datetime import datetime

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


async def synth() -> bytes:
    parts = []
    async for pcm, _ in tts_service.stream_speech(
        "Hello, my name is Juan.", voice="af_heart"
    ):
        parts.append(np.frombuffer(pcm, dtype=np.int16))
    return np.concatenate(parts).astype(np.int16).tobytes()


async def main():
    email = f"lat-{datetime.utcnow().strftime('%H%M%S')}@example.com"
    _, b = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = b["token"]
    audio = await synth()

    async with websockets.connect(
        f"{WS_BASE}/ws/session/job_interview?token={token}"
    ) as ws:
        # warm-up del STT: primer turno carga el modelo faster-whisper
        for i in range(0, len(audio), 32000):
            await ws.send(audio[i : i + 32000])
        await ws.send(json.dumps({"type": "audio_end"}))
        await asyncio.sleep(3)
        try:
            while True:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=1))
                if m.get("type") == "tutor_text_chunk":
                    break
        except asyncio.TimeoutError:
            pass

        # medición real (turno 2, modelos ya cargados)
        t0 = time.perf_counter()
        for i in range(0, len(audio), 32000):
            await ws.send(audio[i : i + 32000])
        await ws.send(json.dumps({"type": "audio_end"}))

        stt_time = None
        first_token = None
        while True:
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=30))
            except asyncio.TimeoutError:
                break
            if m.get("type") == "transcript_final" and stt_time is None:
                stt_time = time.perf_counter()
            if m.get("type") == "tutor_text_chunk" and first_token is None:
                first_token = time.perf_counter()
                break
        await ws.send(json.dumps({"type": "session_end"}))

        total = first_token - t0 if first_token else None
        stt = (stt_time - t0) * 1000 if stt_time else None
        print(f"STT -> transcript: {stt:.0f} ms" if stt else "STT: n/a")
        print(f"Audio -> primer token del tutor: {total:.2f} s" if total else "Tutor: no respondió")

    ok = total is not None and total < 5.0
    print("\n" + ("RESULTADO: OK (< 5s)" if ok else "RESULTADO: FALLO/limite"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
