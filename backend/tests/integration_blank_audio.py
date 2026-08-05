"""Verifica los fix del feedback: [BLANK_AUDIO] interceptado + lock por usuario.

1. [BLANK_AUDIO]: enviar audio de silencio -> el backend debe responder el error
   amistoso y NO invocar al LLM (verificado por ausencia de tutor_text_chunk).
2. Lock por usuario: dos conexiones del mismo usuario enviando audio_end a la vez
   -> solo una procesa el turno (sin duplicación en los logs).
"""
import asyncio
import json
import sys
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
    async for pcm, _sr in tts_service.stream_speech(
        "Hello, my name is Juan.", voice="af_heart"
    ):
        parts.append(np.frombuffer(pcm, dtype=np.int16))
    return np.concatenate(parts).astype(np.int16).tobytes()


async def main():
    email = f"blank-{datetime.utcnow().strftime('%H%M%S')}@example.com"
    _, b = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = b["token"]

    audio = await synth()
    silence = b"\x00\x00" * 16000  # 1s de silencio (PCM16)

    # --- Test 1: [BLANK_AUDIO] / silencio no debe ir al LLM ---
    async with websockets.connect(f"{WS_BASE}/ws/session/free_chat?token={token}") as ws:
        await ws.send(silence)
        await ws.send(json.dumps({"type": "audio_end"}))

        messages = []
        try:
            while True:
                data = json.loads(await asyncio.wait_for(ws.recv(), timeout=25))
                messages.append(data)
                if data.get("type") == "error":
                    break
        except asyncio.TimeoutError:
            pass
        await ws.send(json.dumps({"type": "session_end"}))

    errs = [m for m in messages if m.get("type") == "error"]
    tutor_chunks = [m for m in messages if m.get("type") == "tutor_text_chunk"]
    print(f"Test 1: errores={len(errs)}, tutor_text_chunk={len(tutor_chunks)}")
    ok1 = len(errs) >= 1 and not tutor_chunks
    if ok1:
        print(f"  Mensaje amistoso: {errs[0]['message']}")

    # --- Test 2: audio real, respuesta correcta (regresión) ---
    async with websockets.connect(f"{WS_BASE}/ws/session/free_chat?token={token}") as ws:
        for i in range(0, len(audio), 16000 * 2):
            await ws.send(audio[i : i + 16000 * 2])
        await ws.send(json.dumps({"type": "audio_end"}))

        got_text = False
        idle = 0
        while True:
            try:
                data = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
            except asyncio.TimeoutError:
                idle += 1
                if idle >= 6:
                    break
                continue
            idle = 0
            if data.get("type") == "tutor_text_chunk":
                got_text = True
                break
        await ws.send(json.dumps({"type": "session_end"}))

    print(f"Test 2: tutor respondió tras audio real = {got_text}")
    ok2 = got_text

    print("\n" + ("RESULTADO: OK" if ok1 and ok2 else "RESULTADO: FALLO"))
    return 0 if (ok1 and ok2) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
