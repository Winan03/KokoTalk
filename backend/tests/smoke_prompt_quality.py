"""Prueba la calidad de respuesta del LLM con el nuevo prompt del free_chat."""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.database import SessionLocal
from app.models import Scenario
from app.services.llm_service import llm_service


async def run(history):
    with SessionLocal() as db:
        s = db.query(Scenario).filter(Scenario.id == "free_chat").first()
        prompt = s.system_prompt
    messages = [{"role": "system", "content": prompt}] + history
    chunks = []
    async for t in llm_service.stream_chat(messages):
        chunks.append(t)
    return "".join(chunks)


async def main():
    print("=== Turno 1: usuario dice 'hola' (primer turno) ===")
    r1 = await run([{"role": "user", "content": "hola"}])
    print("TUTOR:", r1)
    print("\nContiene markdown (*):", "*" in r1, "| Contiene emoji:", any(ord(c) > 0x1F000 for c in r1))
    await llm_service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
