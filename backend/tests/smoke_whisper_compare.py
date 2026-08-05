"""Compara Whisper: language='en' vs auto-detección, con audio real."""
import asyncio
from pathlib import Path

import numpy as np
from pywhispercpp.model import Model

from app.services import tts_service
from app.config import settings

MODEL = str(settings.WHISPER_MODEL_PATH)


async def synth() -> np.ndarray:
    parts = []
    async for pcm, _sr in tts_service.stream_speech(
        "Hello, my name is Juan and I am looking for a job.", voice="af_heart"
    ):
        parts.append(np.frombuffer(pcm, dtype=np.int16))
    return np.concatenate(parts).astype(np.float32) / 32768.0


def run(model_kwargs, label):
    m = Model(model=MODEL, print_realtime=False, print_progress=False,
              print_timestamps=False, **model_kwargs)
    segs = m.transcribe(AUDIO)
    print(f"{label}: {[s.text for s in segs]}")


async def main():
    global AUDIO
    AUDIO = await synth()
    print(f"Audio: {len(AUDIO)} samples")
    run({"language": "en"}, "language='en'")
    run({"language": "", "detect_language": True}, "auto-detect")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
