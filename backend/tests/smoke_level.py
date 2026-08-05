"""Prueba del estimador de nivel CEFR con LLM real."""
import asyncio

from app.services import level_estimator


async def main():
    cases = [
        "Hello, my name is Juan and I am looking for a job.",
        "Yo quiero practice english because I need work.",
        "Notwithstanding the aforementioned complexities, one could plausibly argue that the geopolitical landscape has undergone significant transformation over the past decade.",
    ]
    for c in cases:
        level = await level_estimator.estimate_level(c)
        print(f"{c[:60]!r}... -> {level.value if level else 'None'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
