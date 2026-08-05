"""Router WebSocket: /ws/session/{scenario_id}?token=<jwt>

Protocolo según SPEC sección 5. Los frames binarios transportan audio PCM16;
los frames de texto son JSON de control. Autenticado por token JWT en query param.
Concurrencia: si se supera MAX_CONCURRENT_SESSIONS, la conexión espera en cola
y recibe queue_position (SPEC sección 7). Crea y persiste una Session con sus
Turn en cada turno de voz (Fase 2). Detecta errores y usa RAG (Fase 3).
"""
import asyncio
import json
import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Scenario, Session, Turn, User, Speaker
from app.rag import chroma
from app.security import decode_token
from app.services import stt_service, error_detector, level_estimator, code_switch
from app.services.llm_service import llm_service
from app.services import tts_service
from app.services.queue_manager import QueueTicket, queue_manager

logger = logging.getLogger(__name__)

router = APIRouter()

_END_PUNCTUATION = {".", "!", "?", "\n"}

# Lock por usuario para impedir que dos conexiones WebSocket del mismo usuario
# procesen el mismo turno a la vez (causa de respuestas duplicadas cuando una
# reconexión deja dos conexiones activas).
_user_locks: dict[str, asyncio.Lock] = {}
_user_locks_guard = asyncio.Lock()

# Diagnóstico: cuántas conexiones WS activas hay por usuario.
_active_connections: dict[str, set[str]] = {}  # user_id -> set de connection_id
_connections_guard = asyncio.Lock()
_websockets_by_id: dict[str, WebSocket] = {}  # connection_id -> websocket (para cerrar duplicados)


async def _register_connection(user_id: str, connection_id: str, ws: WebSocket) -> int:
    """Registra una conexión. Si el usuario ya tiene otra activa, la cierra.

    Devuelve cuántas conexiones quedan activas para el usuario.
    """
    async with _connections_guard:
        conns = _active_connections.setdefault(user_id, set())
        conns.add(connection_id)
        _websockets_by_id[connection_id] = ws
        if len(conns) > 1:
            # Cerrar todas las conexiones previas del mismo usuario: solo debe
            # haber UNA sesión activa. Esto elimina el duplicado de raíz.
            for old_cid in list(conns):
                if old_cid == connection_id:
                    continue
                old_ws = _websockets_by_id.pop(old_cid, None)
                conns.discard(old_cid)
                if old_ws is not None:
                    logger.warning(
                        "[conn=%s] Cerrando conexión previa %s del mismo usuario "
                        "para evitar duplicación.",
                        connection_id, old_cid,
                    )
                    try:
                        await old_ws.close(code=4000, reason="replaced_by_new_connection")
                    except Exception:  # noqa: BLE001
                        pass
        return len(conns)


async def _unregister_connection(user_id: str, connection_id: str) -> int:
    async with _connections_guard:
        conns = _active_connections.get(user_id)
        if not conns:
            return 0
        conns.discard(connection_id)
        _websockets_by_id.pop(connection_id, None)
        if not conns:
            _active_connections.pop(user_id, None)
        return len(conns)


async def _get_user_lock(user_id: str) -> asyncio.Lock:
    async with _user_locks_guard:
        if user_id not in _user_locks:
            _user_locks[user_id] = asyncio.Lock()
        return _user_locks[user_id]


@router.websocket("/ws/session/{scenario_id}")
async def session_endpoint(websocket: WebSocket, scenario_id: str):
    token = websocket.query_params.get("token")
    user_id = decode_token(token) if token else None

    if user_id is None:
        await websocket.accept()
        await websocket.send_text(
            json.dumps({"type": "error", "message": "Token de autenticación inválido o faltante"})
        )
        await websocket.close(code=4401)
        return

    await websocket.accept()

    connection_id = uuid.uuid4().hex[:8]
    active = await _register_connection(user_id, connection_id, websocket)
    logger.info(
        "[conn=%s] WebSocket aceptado: scenario=%s user=%s "
        "(conexiones activas de este usuario: %d)",
        connection_id, scenario_id, user_id, active,
    )

    async def notify_position(position: int, wait_s: int):
        try:
            await websocket.send_text(
                json.dumps({
                    "type": "queue_position",
                    "position": position,
                    "estimated_wait_s": wait_s,
                })
            )
        except Exception:  # noqa: BLE001
            pass

    ticket: QueueTicket = await queue_manager.acquire(on_position=notify_position)
    try:
        if ticket.position > 0:
            # Espera en cola vigilando desconexión del cliente.
            disconnect = asyncio.create_task(websocket.receive())
            wait_task = asyncio.create_task(queue_manager.wait_active(ticket))
            done, pending = await asyncio.wait(
                {disconnect, wait_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            if disconnect in done:
                # Recuperar la excepción (p.ej. WebSocketDisconnect) para no
                # dejar la task con un error no capturado.
                try:
                    await disconnect
                except Exception:  # noqa: BLE001
                    pass
                logger.info("Cliente se desconectó mientras esperaba en cola")
                await queue_manager.cancel(ticket)
                return

        if ticket.position == 0:
            logger.info("Sesión activada: scenario=%s user=%s", scenario_id, user_id)

        # Validar escenario y crear la Session en BD (solo al ser activado).
        db = SessionLocal()
        try:
            scenario_row = db.execute(
                select(Scenario).where(Scenario.id == scenario_id)
            ).scalar_one_or_none()
            user = db.get(User, user_id)
            if scenario_row is None or user is None:
                await websocket.send_text(
                    json.dumps({"type": "error", "message": "Scenario o usuario no encontrado"})
                )
                await websocket.close(code=4404)
                return

            system_prompt = scenario_row.system_prompt
            user_cefr = user.cefr_level
            session_row = Session(user_id=user.id, scenario_id=scenario_row.id)
            db.add(session_row)
            db.commit()
            db.refresh(session_row)
            session_id = session_row.id
        finally:
            db.close()

        history: list[dict] = []
        audio_buffer = bytearray()
        user_turns: list[str] = []
        is_first_turn = True
        turn_in_progress = asyncio.Lock()  # guard anti-duplicación (feedback paso 4)

        async def build_system_prompt(user_text: str) -> str:
            """Construye el system_prompt del escenario + perfil RAG + material
            + reglas de code-switching (SPEC secciones 9 y 11)."""
            prompt = system_prompt

            # Nivel CEFR del usuario (estimado o del primer turno).
            level_hint = ""
            if user_cefr is not None:
                level_hint = f"\n\n[Nivel estimado del estudiante: {user_cefr.value}]"
            prompt += level_hint

            # Reglas de code-switching (SPEC 11.2).
            prompt += (
                "\n\n[Reglas de code-switching] Si el estudiante responde en "
                "español o mezcla idiomas: no lo regañes ni lo penalices; "
                "reformula su idea en inglés y sugiere la frase para que la repita "
                "(ej. 'Try saying that in English — you can say: ...'). El simple "
                "uso de español no cuenta como error gramatical."
            )

            # Perfil de errores del usuario (RAG, SPEC sección 9).
            profile = chroma.query_errors(user_id, user_text)
            if profile:
                lines = ["\n\n[Perfil de errores del estudiante - úsalo para dar "
                         "feedback contextual, sin corregir en voz alta]"]
                for err in profile:
                    lines.append(
                        f"- [{err['category']}] {err['description']} "
                        f"(frecuencia {err['frequency_count']}). "
                        f"Corrección: {err['correction']}"
                    )
                prompt += "\n".join(lines)

            # Material propio del usuario (RAG extendido, SPEC 11.3).
            material = chroma.query_materials(user_id, user_text)
            if material:
                lines = ["\n\n[Material del estudiante - úsalo como vocabulario o "
                         "contexto cuando sea relevante]"]
                lines += [f"- {m}" for m in material]
                prompt += "\n".join(lines)

            return prompt

        async def estimate_level_if_first(text: str):
            """Estima el nivel del usuario con su primer turno y lo persiste."""
            nonlocal is_first_turn, user_cefr
            if not is_first_turn or user_cefr is not None:
                return
            is_first_turn = False
            level = await level_estimator.estimate_level(text)
            if level is None:
                return
            user_cefr = level
            db = SessionLocal()
            try:
                row = db.get(User, user_id)
                row.cefr_level = level
                db.commit()
            finally:
                db.close()
            logger.info("Nivel estimado para %s: %s", user_id, level.value)

        async def persist_turn(speaker: Speaker, text: str, audio_duration_ms: int = 0):
            """Guarda un turno y actualiza el transcript JSON de la sesión."""
            db = SessionLocal()
            try:
                row = db.get(Session, session_id)
                turn = Turn(
                    session_id=session_id,
                    speaker=speaker,
                    text=text,
                    audio_duration_ms=audio_duration_ms,
                )
                db.add(turn)
                transcript = list(row.transcript or [])
                transcript.append(
                    {
                        "speaker": speaker.value,
                        "text": text,
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                )
                row.transcript = transcript
                db.commit()
            finally:
                db.close()

        async def close_session():
            db = SessionLocal()
            try:
                row = db.get(Session, session_id)
                row.ended_at = datetime.utcnow()
                db.commit()
            finally:
                db.close()

        async def synthesize_and_send(sentence: str):
            if not sentence:
                return
            try:
                async for pcm, _sr in tts_service.stream_speech(sentence):
                    await websocket.send_bytes(pcm)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Error en TTS")
                await websocket.send_text(
                    json.dumps({"type": "error", "message": f"TTS error: {exc}"})
                )

        async def handle_user_turn():
            """Procesa un turno de voz (STT -> LLM -> TTS).

            Dos niveles de guard anti-duplicación:
            1. turn_in_progress (por conexión): ignora audio_end extra si esta
               conexión ya está procesando un turno.
            2. _user_locks[user_id] (por usuario): si hay OTRA conexión del mismo
               usuario procesando un turno (reconexión duplicada), se espera a
               que termine en vez de procesar el mismo audio dos veces.
            """
            if not audio_buffer:
                return
            if turn_in_progress.locked():
                logger.warning(
                    "[conn=%s] audio_end ignorado: ya hay un turno en curso",
                    connection_id,
                )
                return

            async with turn_in_progress:
                user_lock = await _get_user_lock(user_id)
                async with user_lock:
                    turn_id = uuid.uuid4().hex[:8]
                    turn_start = datetime.utcnow()
                    logger.info("[conn=%s] [turn=%s] inicio de turno", connection_id, turn_id)

                    pcm = bytes(audio_buffer)
                    audio_buffer.clear()
                    audio_duration_ms = int(len(pcm) / 2 / 16)  # 16kHz mono int16

                    stt_t0 = datetime.utcnow()
                    # El primer turno detecta el idioma una vez (lento), los
                    # siguientes usan el idioma fijo (rápido).
                    text = await asyncio.to_thread(
                        stt_service.transcribe, pcm, is_first_turn
                    )
                    stt_dt = (datetime.utcnow() - stt_t0).total_seconds()
                    text = text.strip()
                    # faster-whisper devuelve "[BLANK_AUDIO]" cuando no oye voz
                    # (silencio/ruido/corte corto). No mandar eso al LLM: se
                    # avisa al usuario y no se gasta un turno de conversación.
                    if not text or "[BLANK_AUDIO]" in text.upper():
                        logger.warning(
                            "[conn=%s] [turn=%s] sin voz (blank/empty) tras %.1fs",
                            connection_id, turn_id, stt_dt,
                        )
                        await websocket.send_text(
                            json.dumps({
                                "type": "error",
                                "message": "No te escuché. Intenta de nuevo.",
                            })
                        )
                        return

                    logger.info(
                        "[conn=%s] [turn=%s] STT en %.1fs: %.120s",
                        connection_id, turn_id, stt_dt, text,
                    )
                    await websocket.send_text(
                        json.dumps({"type": "transcript_final", "text": text})
                    )
                    await persist_turn(Speaker.user, text, audio_duration_ms)
                    user_turns.append(text)

                    # Code-switching (SPEC 11.2): el STT transcribe el español de
                    # forma fonética como "inglés". Si el texto parece español,
                    # añadimos una instrucción para que el tutor responda con
                    # scaffolding en español en vez de inglés puro.
                    # El PRIMER turno es siempre onboarding: responder en español
                    # (aunque "hola" suene como "aller" y el detector no lo capte).
                    spanish = code_switch.looks_spanish(text) or is_first_turn
                    if spanish:
                        user_content = (
                            f"[El estudiante respondió en español (o es el primer "
                            f"turno de onboarding). Trátalo como español: explica "
                            f"en español, da el ejemplo en inglés y pídele que lo "
                            f"repita. No respondas solo en inglés.]\n{text}"
                        )
                        logger.info(
                            "[conn=%s] [turn=%s] code-switching: español detectado",
                            connection_id, turn_id,
                        )
                    else:
                        user_content = text
                    history.append({"role": "user", "content": user_content})

                    # La estimación de nivel (SPEC 11.1) corre en background para
                    # no añadir latencia al streaming de la respuesta del tutor.
                    estimate_task = asyncio.create_task(estimate_level_if_first(text))

                    messages = [
                        {"role": "system", "content": await build_system_prompt(text)}
                    ] + history

                    logger.info(
                        "[conn=%s] [turn=%s] invocando LLM (streaming)",
                        connection_id, turn_id,
                    )
                    full_response = ""
                    sentence_buffer = ""
                    llm_t0 = datetime.utcnow()

                    async for token in llm_service.stream_chat(messages):
                        full_response += token
                        sentence_buffer += token
                        await websocket.send_text(
                            json.dumps({"type": "tutor_text_chunk", "text": token})
                        )
                        if token and token[-1] in _END_PUNCTUATION:
                            await synthesize_and_send(sentence_buffer.strip())
                            sentence_buffer = ""

                    if sentence_buffer.strip():
                        await synthesize_and_send(sentence_buffer.strip())

                    if full_response.strip():
                        await persist_turn(Speaker.tutor, full_response.strip())
                    history.append({"role": "assistant", "content": full_response.strip()})

                    # Asegurar que la estimación de nivel en background termine
                    # si la sesión sigue abierta (si falla, se loguea).
                    try:
                        await estimate_task
                        llm_dt = (datetime.utcnow() - llm_t0).total_seconds()
                        total_dt = (datetime.utcnow() - turn_start).total_seconds()
                        logger.info(
                            "[conn=%s] [turn=%s] turno completado "
                            "(LLM %.1fs, total %.1fs)",
                            connection_id, turn_id, llm_dt, total_dt,
                        )
                    except Exception:  # noqa: BLE001
                        logger.warning("Estimación de nivel falló", exc_info=True)

        try:
            while True:
                message = await websocket.receive()
                if message.get("bytes") is not None:
                    audio_buffer.extend(message["bytes"])
                elif message.get("text") is not None:
                    data = json.loads(message["text"])
                    msg_type = data.get("type")
                    if msg_type == "audio_end":
                        await handle_user_turn()
                    elif msg_type == "session_end":
                        logger.info("Sesión finalizada por el cliente")
                        break
        except WebSocketDisconnect:
            logger.info("Cliente desconectado")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error en sesión")
            try:
                await websocket.send_text(
                    json.dumps({"type": "error", "message": str(exc)})
                )
            except Exception:
                pass
        finally:
            await close_session()
            if user_turns:
                try:
                    db = SessionLocal()
                    try:
                        count = await error_detector.run_error_analysis(
                            db, user_id, session_id, user_turns
                        )
                        logger.info("Errores detectados y persistidos: %d", count)
                    finally:
                        db.close()
                except Exception:  # noqa: BLE001
                    logger.exception("Error en análisis de errores")
    finally:
        await queue_manager.release(ticket)
        remaining = await _unregister_connection(user_id, connection_id)
        logger.info(
            "[conn=%s] conexión cerrada (conexiones restantes del usuario: %d)",
            connection_id, remaining,
        )
