"""Integración Fase 2: WS autenticado + persistencia Session/Turn en SQLite.

1. Registra/login un usuario de prueba.
2. Abre WS con ?token=.
3. Envía audio y verifica transcript_final + tutor_text + audio TTS.
4. Verifica en BD: Session creada, 2 Turn (user+tutor), ended_at seteado,
   transcript JSON actualizado, y GET /sessions/{id}/summary.
"""
import asyncio
import json
import sys
import urllib.request
from datetime import datetime

import numpy as np
import websockets

from app.database import SessionLocal
from app.models import Session, Turn
from app.services import tts_service

BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
PHRASE = "Hello, my name is Juan and I am looking for a job."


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
    email = f"ws-{suffix}@example.com"
    _, body = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = body["token"]
    print(f"Registrado {email} | token OK")

    audio = await synthesize_phrase()
    print(f"Audio: {len(audio)} bytes")

    async with websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={token}") as ws:
        for i in range(0, len(audio), 16000 * 2):
            await ws.send(audio[i : i + 16000 * 2])
        await ws.send(json.dumps({"type": "audio_end"}))

        transcript_final = None
        tutor_text = []
        tts_bytes = 0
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
                    transcript_final = data["text"]
                    print(f"[STT] {transcript_final}")
                elif data["type"] == "tutor_text_chunk":
                    tutor_text.append(data["text"])
                elif data["type"] == "error":
                    print(f"[ERROR] {data['message']}")
            else:
                tts_bytes += len(msg)

        await ws.send(json.dumps({"type": "session_end"}))

    print(f"[LLM] {' '.join(tutor_text)}")
    print(f"[TTS] {tts_bytes} bytes")

    # Verificar persistencia
    with SessionLocal() as db:
        session = (
            db.query(Session)
            .order_by(Session.started_at.desc())
            .first()
        )
        turns = db.query(Turn).filter(Turn.session_id == session.id).order_by(Turn.timestamp).all()
        print(f"\n[BD] Session id={session.id[:8]} | ended_at={session.ended_at is not None} | transcript_len={len(session.transcript or [])}")
        for t in turns:
            print(f"[BD] Turn {t.speaker.value}: {t.text[:60]}... ({t.audio_duration_ms}ms)")

        _, summary = http(
            "GET", f"/sessions/{session.id}/summary", token=token
        )
        print(f"\n[API] summary: {len(summary['transcript'])} turns | wpm_avg={summary['wpm_avg']}")

        ok = True
        if not transcript_final:
            ok = False
            print("FALLO: sin transcript")
        if not tutor_text:
            ok = False
            print("FALLO: sin texto tutor")
        if tts_bytes < 1000:
            ok = False
            print("FALLO: sin audio TTS")
        if session.ended_at is None:
            ok = False
            print("FALLO: session sin ended_at")
        if len(turns) != 2 or {t.speaker.value for t in turns} != {"user", "tutor"}:
            ok = False
            print(f"FALLO: turns esperados 2 (user+tutor), hay {len(turns)}")
        if len(summary["transcript"]) != 2:
            ok = False
            print("FALLO: summary no refleja los turnos")

        print("\n" + ("RESULTADO: OK" if ok else "RESULTADO: FALLO"))
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
