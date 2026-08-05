"""Tests de la Fase 1: contrato WebSocket y conversión de audio."""
import json
import time
import unittest

import numpy as np


def _make_pcm16_wav(duration_s=0.8, freq=220.0, sample_rate=16000) -> bytes:
    """Genera un tono PCM16 (no habla real, solo valida el transporte)."""
    t = np.arange(int(duration_s * sample_rate)) / sample_rate
    tone = np.sin(2 * np.pi * freq * t).astype(np.float32)
    return (tone * 0.3 * 32767).astype(np.int16).tobytes()


class TestAudioConversion(unittest.TestCase):
    def test_pcm16_to_float32_roundtrip(self):
        from app.services.stt_service import pcm16_to_float32

        raw = _make_pcm16_wav(0.1)
        arr = pcm16_to_float32(raw)
        self.assertEqual(arr.dtype, np.float32)
        self.assertAlmostEqual(float(arr.max()), 0.3, places=2)
        self.assertTrue((arr >= -1.0).all() and (arr <= 1.0).all())

    def test_float32_to_pcm16_roundtrip(self):
        from app.services.tts_service import float32_to_pcm16

        audio = np.clip(np.linspace(-1, 1, 1000), -1, 1).astype(np.float32)
        pcm = float32_to_pcm16(audio)
        self.assertEqual(len(pcm), 2000)
        decoded = np.frombuffer(pcm, dtype=np.int16)
        self.assertAlmostEqual(decoded.min() / 32767.0, -1.0, places=2)
        self.assertAlmostEqual(decoded.max() / 32767.0, 1.0, places=2)


class TestWebSocketProtocol(unittest.TestCase):
    def test_messages_are_valid_json(self):
        for msg in [
            {"type": "audio_end"},
            {"type": "session_end"},
        ]:
            json.dumps(msg)


if __name__ == "__main__":
    unittest.main()
