"""Integración: cliente que se desconecta mientras está en cola.

Verificación por comportamiento (el servidor corre en otro proceso):
1. ws1 y ws2 activos.
2. ws3 entra en cola (pos 1) y se desconecta sin activarse.
3. ws4 entra en cola -> debe quedar en pos 1 (no 2), probando que
   ws3 fue removido de la cola.
4. Al cerrar ws1, ws4 debe ser activado (pos 0).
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


async def next_queue_position(ws):
    while True:
        data = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
        if data["type"] == "queue_position":
            return data["position"]


async def main():
    suffix = datetime.utcnow().strftime("%H%M%S")
    tokens = []
    for i in range(4):
        email = f"cancel-{suffix}-{i}@example.com"
        _, body = http("POST", "/auth/register", {"email": email, "password": "pass1234"})
        tokens.append(body["token"])

    ws1 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[0]}")
    ws2 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[1]}")
    await asyncio.sleep(0.5)

    ws3 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[2]}")
    p3 = await next_queue_position(ws3)
    print(f"ws3 entró en cola: pos={p3}")
    assert p3 == 1

    # ws3 se desconecta sin activarse
    await ws3.close()
    await asyncio.sleep(1.0)

    # ws4 entra en cola: debe ser pos 1 (ws3 ya no ocupa lugar)
    ws4 = await websockets.connect(f"{WS_BASE}/ws/session/job_interview?token={tokens[3]}")
    p4 = await next_queue_position(ws4)
    print(f"ws4 entró en cola tras cancelar ws3: pos={p4}")
    assert p4 == 1, f"ws4 debería estar en pos 1, recibió {p4}"

    # Al cerrar ws1, ws4 debe activarse (pos 0)
    await ws1.close()
    p4_after = await next_queue_position(ws4)
    print(f"ws4 tras cerrar ws1: pos={p4_after}")
    assert p4_after == 0, f"ws4 debería activarse, recibió {p4_after}"

    await ws4.close()
    await ws2.close()

    print("\nRESULTADO: OK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
