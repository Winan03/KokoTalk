"""Verifica el lock por usuario: dos conexiones del mismo user no duplican.

Abre 2 WS del mismo usuario, envía audio a ambos simultáneamente y verifica
que solo UNA respuesta del tutor llega por cada conexión (sin duplicación).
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


async def synth() -> bytes:
    parts = []
    async for pcm, _sr in tts_service.stream_speech(
        "My name is Juan.", voice="af_heart"
    ):
        parts.append(np.frombuffer(pcm, dtype=np.int16))
    return np.concatenate(parts).astype(np.int16).tobytes()


async def main():
    email = f"lock2-{datetime.utcnow().strftime('%H%M%S')}@example.com"
    _, b = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = b["token"]
    audio = await synth()

    # Dos conexiones del MISMO usuario, audio enviado a ambas a la vez.
    # (audio corto: ~1.5s, suficiente para STT sin exceder límites de WS)
    async def run_conn(token, audio, label):
        tutor_chunks = []
        try:
            async with websockets.connect(
                f"{WS_BASE}/ws/session/free_chat?token={token}"
            ) as ws:
                for i in range(0, len(audio), 32000):
                    await ws.send(audio[i : i + 32000])
                await ws.send(json.dumps({"type": "audio_end"}))
                idle = 0
                while True:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=8)
                    except asyncio.TimeoutError:
                        idle += 1
                        if idle >= 8:
                            break
                        continue
                    idle = 0
                    if isinstance(msg, str):
                        data = json.loads(msg)
                        if data.get("type") == "tutor_text_chunk":
                            tutor_chunks.append(data.get("text", ""))
                        if data.get("type") == "error":
                            break
                await ws.send(json.dumps({"type": "session_end"}))
        except websockets.exceptions.ConnectionClosed as e:
            # La conexión 1 es reemplazada por la 2 (código 4000): esperado.
            code = e.rcvd.code if e.rcvd else (e.code or "?")
            print(f"  {label}: conexión cerrada por el servidor ({code})")
        return label, tutor_chunks

    r1 = asyncio.create_task(run_conn(token, audio, "conn1"))
    await asyncio.sleep(0.5)  # dejar que conn1 se registre primero
    r2 = asyncio.create_task(run_conn(token, audio, "conn2"))
    results = await asyncio.gather(r1, r2)

    # La conexión 2 reemplaza a la 1: SOLO conn2 debe responder.
    # conn1 debe quedar cerrada por el servidor (4000 replaced_by_new_connection).
    conn1_chunks = dict(results).get("conn1", [])
    conn2_chunks = dict(results).get("conn2", [])
    print(f"conn1: {len(conn1_chunks)} chunks (debe ser 0: reemplazada)")
    print(f"conn2: {len(conn2_chunks)} chunks | {' '.join(conn2_chunks)[:80]!r}")

    ok = len(conn1_chunks) == 0 and len(conn2_chunks) > 0
    print("\n" + ("RESULTADO: OK (solo 1 conexión responde)" if ok else "RESULTADO: FALLO"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
