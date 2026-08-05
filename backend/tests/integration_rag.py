"""Integración Fase 3: detección de errores + RAG del perfil.

1. Registra un usuario.
2. Abre WS y habla con una frase con error gramatical ("since/for").
3. Cierra la sesión -> debe ejecutar error_detector.
4. Verifica ErrorEntry en BD, RAG en Chroma, y GET /users/me/errors.
"""
import asyncio
import json
import sys
import urllib.request
from datetime import datetime

import numpy as np
import websockets

from app.database import SessionLocal
from app.models import ErrorEntry, User
from app.rag import chroma
from app.services import tts_service

BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
PHRASE = "I live in this city since 2019."


def http(method, path, body=None, token=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req) as resp:
        return resp.status, json.loads(resp.read().decode())


async def synthesize_phrase() -> bytes:
    parts = []
    async for pcm, _sr in tts_service.stream_speech(PHRASE, voice="af_heart"):
        parts.append(np.frombuffer(pcm, dtype=np.int16))
    return np.concatenate(parts).astype(np.int16).tobytes()


async def main():
    suffix = datetime.utcnow().strftime("%H%M%S")
    email = f"rag-{suffix}@example.com"
    _, body = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = body["token"]
    print(f"Registrado {email}")

    audio = await synthesize_phrase()
    async with websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={token}") as ws:
        for i in range(0, len(audio), 16000 * 2):
            await ws.send(audio[i : i + 16000 * 2])
        await ws.send(json.dumps({"type": "audio_end"}))

        stt_text = None
        idle = 0
        while True:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=8.0)
            except asyncio.TimeoutError:
                idle += 1
                if idle >= 12:
                    break
                continue
            idle = 0
            if isinstance(msg, str):
                data = json.loads(msg)
                if data["type"] == "transcript_final":
                    stt_text = data["text"]
                    print(f"[STT] {stt_text}")
                elif data["type"] == "error":
                    print(f"[ERROR] {data['message']}")

        await ws.send(json.dumps({"type": "session_end"}))
        # Esperar a que el servidor cierre (ejecuta el análisis de errores).
        await asyncio.sleep(40)

    print("Sesión cerrada. Verificando detección de errores...")

    ok = True

    # 1. ErrorEntry en BD
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        errors = (
            db.query(ErrorEntry)
            .filter(ErrorEntry.user_id == user.id)
            .all()
        )
        print(f"[BD] ErrorEntry encontrados: {len(errors)}")
        for e in errors:
            print(f"  - [{e.category.value}] {e.description} | freq={e.frequency_count}")
        if not errors:
            ok = False
            print("FALLO: no se generó ErrorEntry (¿el STT transcribió el error correctamente?)")

    # 2. RAG en Chroma
    rag_hits = chroma.query_errors(user.id, "I have been living in this city since 2020")
    print(f"[RAG] hits recuperados: {len(rag_hits)}")
    for h in rag_hits:
        print(f"  - [{h['category']}] {h['description']}")
    if not rag_hits:
        ok = False
        print("FALLO: Chroma no recuperó el perfil")

    # 3. GET /users/me/errors
    status, body = http("GET", "/users/me/errors", token=token)
    print(f"[API] GET /users/me/errors -> {status} | {len(body)} errores")
    if status != 200 or not body:
        ok = False
        print("FALLO: GET /users/me/errors vacío")

    print("\n" + ("RESULTADO: OK" if ok else "RESULTADO: FALLO"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
