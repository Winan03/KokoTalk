"""Prueba del detector de errores con LLM real (Ollama)."""
import asyncio

from app.services import error_detector


async def main():
    turns = [
        "I live in this city since 2019.",
        "Yesterday I go to the supermarket and buy some food.",
        "She don't like coffee.",
    ]
    errors = await error_detector.detect_errors(turns)
    print(f"Errores detectados: {len(errors)}")
    for e in errors:
        print(f"- [{e['category']}] {e['description']}")
        print(f"    ejemplo: {e['example_quote']}")
        print(f"    corrección: {e['correction']}")
    return 0 if errors else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
