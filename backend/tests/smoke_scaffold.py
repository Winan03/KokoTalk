"""Prueba scaffolding: usuario responde en español mezclado -> corrección activa."""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8")

from app.database import SessionLocal
from app.models import Scenario
from app.services.llm_service import llm_service


async def chat(prompt, user_text):
    msgs = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": "hola"},
        {"role": "assistant", "content": "¿Qué te gustaría practicar hoy?"},
        {"role": "user", "content": user_text},
    ]
    chunks = []
    async for t in llm_service.stream_chat(msgs):
        chunks.append(t)
    return "".join(chunks)


async def main():
    with SessionLocal() as db:
        s = db.query(Scenario).filter(Scenario.id == "free_chat").first()
        prompt = s.system_prompt

    print("=== Caso 1: responde en español con error ('yo gusta música') ===")
    print("TUTOR:", await chat(prompt, "yo gusta la música mucho"))
    print()
    print("=== Caso 2: dice no entender ===")
    print("TUTOR:", await chat(prompt, "no comprendo, no sé cómo decir esto"))
    await llm_service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
