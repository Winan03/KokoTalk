"""Punto de entrada FastAPI (Fase 2: modelos SQLite + auth)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import init_db
from app.routers import auth, materials, scenarios, sessions, ws
from app.services import stt_service, tts_service
from app.services.llm_service import llm_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # Precargar modelos STT y TTS en memoria para que el primer turno de
    # cualquier usuario no pague la carga del modelo (varios segundos).
    stt_service._get_model()
    tts_service._get_kokoro()
    logging.getLogger("app.main").info("Modelos STT y TTS precargados")
    yield
    await llm_service.close()


app = FastAPI(title="KokoTalk - Asesor de Inglés Conversacional", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    # Permitir localhost/127.0.0.1 en CUALQUIER puerto (Vite elige puerto
    # automáticamente si 5173 está ocupado, p.ej. 5174). Sin esto, el preflight
    # OPTIONS devuelve 400 y el navegador muestra "no se pudo conectar".
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ws.router)
app.include_router(auth.router)
app.include_router(scenarios.router)
app.include_router(sessions.router)
app.include_router(materials.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
