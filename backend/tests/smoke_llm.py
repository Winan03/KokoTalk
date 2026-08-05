"""Prueba aislada del LLM tutor contra Ollama (streaming por token)."""
import asyncio

from app.services.llm_service import LLMService


async def main():
    svc = LLMService()
    msgs = [
        {
            "role": "system",
            "content": "You are a job interviewer. Reply in 1 sentence.",
        },
        {
            "role": "user",
            "content": "Hello, my name is Juan and I am looking for a job.",
        },
    ]
    chunks = []
    async for token in svc.stream_chat(msgs):
        chunks.append(token)
        print(token, end="", flush=True)
    print()
    print(f"CHUNKS: {len(chunks)}")
    await svc.close()


if __name__ == "__main__":
    asyncio.run(main())
