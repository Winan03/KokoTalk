"""Prueba el nuevo system_prompt del modo libre: onboarding en español."""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8")

from app.database import SessionLocal
from app.models import Scenario
from app.services.llm_service import llm_service


async def main():
    with SessionLocal() as db:
        s = db.query(Scenario).filter(Scenario.id == "free_chat").first()
        prompt = s.system_prompt
    print("=== Usuario dice 'hola' (primer turno, modo libre) ===")
    msgs = [{"role": "system", "content": prompt}, {"role": "user", "content": "hola"}]
    chunks = []
    async for t in llm_service.stream_chat(msgs):
        chunks.append(t)
    print("TUTOR:", "".join(chunks))
    await llm_service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
