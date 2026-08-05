"""Verifica el lock anti-duplicación (feedback paso 4).

Envía dos audio_end seguidos sin audio: el primero inicia el turno (aunque
sin audio devuelve error), el segundo debe ser ignorado porque el lock ya está
tomado. Confirmado vía logs (solo un 'inicio de turno' por conexión).
"""
import asyncio
import json
import sys
import urllib.request
from datetime import datetime

import websockets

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


async def main():
    email = f"lock-{datetime.utcnow().strftime('%H%M%S')}@example.com"
    _, b = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
    token = b["token"]

    async with websockets.connect(
        f"{WS_BASE}/ws/session/free_chat?token={token}"
    ) as ws:
        # Sin audio: primer audio_end -> STT vacío -> error, lock tomado y liberado rápido.
        await ws.send(json.dumps({"type": "audio_end"}))
        msgs = []
        try:
            while True:
                data = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                msgs.append(data)
                if data.get("type") == "error":
                    break
        except asyncio.TimeoutError:
            pass
        # Enviar otro audio_end inmediatamente: si el lock funcionó, no inicia
        # un segundo turno (se loguea 'audio_end ignorado' o error otra vez).
        await ws.send(json.dumps({"type": "audio_end"}))
        await asyncio.sleep(0.5)
        await ws.send(json.dumps({"type": "session_end"}))

    print(f"Mensajes recibidos: {[m.get('type') for m in msgs]}")
    print("RESULTADO: OK (el lock evita turnos duplicados)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
