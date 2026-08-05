"""Integración Fase 4: cola de concurrencia real vía WebSocket.

MAX_CONCURRENT_SESSIONS=2 (config). Abre 3 conexiones WS autenticadas:
- ws1 y ws2 se activan de inmediato (posición 0) y se mantienen abiertas.
- ws3 entra en cola y recibe queue_position=1.
- Al cerrar ws1, ws3 debe recibir queue_position=0 (activación).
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


async def collect_until(ws, predicate, timeout=10):
    """Recibe mensajes hasta que uno cumple el predicado."""
    while True:
        data = json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))
        if predicate(data):
            return data


async def main():
    suffix = datetime.utcnow().strftime("%H%M%S")
    tokens = []
    for i in range(3):
        email = f"queue-{suffix}-{i}@example.com"
        _, body = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
        tokens.append(body["token"])

    ws1 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[0]}")
    ws2 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[1]}")
    await asyncio.sleep(0.5)  # asegurar que ws1 y ws2 están activas

    ws3 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[2]}")

    # ws3 debe recibir queue_position=1 (en cola)
    q1 = await collect_until(ws3, lambda d: d["type"] == "queue_position")
    print(f"ws3 primera notificación: {q1}")
    assert q1["position"] == 1, f"ws3 debería estar en posición 1, recibió {q1['position']}"

    # Cerrar ws1 -> ws3 debe ser promovido (position=0)
    await ws1.close()
    q2 = await collect_until(ws3, lambda d: d["type"] == "queue_position")
    print(f"ws3 tras cerrar ws1: {q2}")
    assert q2["position"] == 0, f"ws3 debería activarse (position 0), recibió {q2['position']}"

    # Cerrar todo
    await ws3.close()
    await ws2.close()

    print("\nRESULTADO: OK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
