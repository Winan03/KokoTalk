"""Configuración central. Lee variables de entorno según SPEC sección 10."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # /backend
load_dotenv(BASE_DIR / ".env")


class Settings:
    OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    OLLAMA_API_KEY: str = os.getenv("OLLAMA_API_KEY", "")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "gemma4:31b")
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_TTS_VOICE: str = os.getenv("GROQ_TTS_VOICE", "troy")
    WHISPER_MODEL_PATH: Path = Path(
        os.getenv("WHISPER_MODEL_PATH", str(BASE_DIR / "models" / "ggml-small.bin"))
    )
    KOKORO_MODEL_PATH: Path = Path(
        os.getenv("KOKORO_MODEL_PATH", str(BASE_DIR / "models" / "kokoro-v1.0.onnx"))
    )
    KOKORO_VOICES_PATH: Path = Path(
        os.getenv("KOKORO_VOICES_PATH", str(BASE_DIR / "models" / "voices-v1.0.bin"))
    )
    KOKORO_VOICE_DEFAULT: str = os.getenv("KOKORO_VOICE_DEFAULT", "af_heart")
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")
    CHROMA_DIR: Path = Path(os.getenv("CHROMA_DIR", str(BASE_DIR / "data" / "chroma")))
    RAG_MAX_ERRORS: int = int(os.getenv("RAG_MAX_ERRORS", "5"))
    MAX_CONCURRENT_SESSIONS: int = int(os.getenv("MAX_CONCURRENT_SESSIONS", "2"))
    AVG_TURN_SECONDS: int = int(os.getenv("AVG_TURN_SECONDS", "30"))
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
    JWT_SECRET: str = os.getenv("JWT_SECRET", "dev-secret-change-me")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24

    WHISPER_SAMPLE_RATE: int = 16000
    WHISPER_THREADS: int = int(os.getenv("WHISPER_THREADS", "8"))
    TTS_SAMPLE_RATE: int = 24000


settings = Settings()
