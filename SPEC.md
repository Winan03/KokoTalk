# SPEC.md — Asesor de Inglés Conversacional (Pipeline Local)

> Este documento es la especificación única de verdad para implementar el producto.
> Referencia complementaria: `ARQUITECTURA.md` (diagrama de pipeline y límites de concurrencia).
> Cualquier ambigüedad debe resolverse a favor de lo escrito aquí, no de suposiciones.

---

## 1. Objetivo del producto

Web app de práctica de inglés hablado mediante conversación de voz en tiempo real con un tutor de IA, enfocada en **fluidez oral**, no en ejercicios de texto tipo chatbot. El tutor mantiene rol de escenario (ej. entrevista de trabajo, restaurante), corrige de forma diferida (no interrumpe), y da seguimiento a errores recurrentes del usuario entre sesiones.

## 2. Fuera de alcance (explícito, para evitar sobre-construcción)

- NO se entrena ningún modelo desde cero.
- NO se usa clonación de voz — Kokoro con voces fijas predefinidas únicamente.
- NO se integra pago/facturación en la v1.
- NO se soporta multi-idioma en la v1 (solo tutor de inglés para hispanohablantes).
- NO se construye app móvil nativa — solo web responsive.
- NO se implementa autenticación social (Google/Apple login) en v1 — solo email+password.

---

## 3. Stack técnico (fijo — no sustituir sin actualizar este documento)

| Capa | Tecnología | Justificación |
|---|---|---|
| Backend | Python 3.11 + FastAPI | Ecosistema maduro para Whisper/Ollama, soporte nativo de WebSockets y async |
| STT | Groq API `whisper-large-v3-turbo` (si `GROQ_API_KEY` existe) con fallback local faster-whisper `small` int8 | Precisión alta y ~1s en nube gratis; local como respaldo |
| LLM | Ollama Cloud (API key), modelo `gemma4:31b` — fallback local `OLLAMA_HOST` si no hay key | Calidad/latencia evaluadas; streaming directo sin modo thinking; local como respaldo |
| TTS | Kokoro-82M | Ver `ARQUITECTURA.md` |
| Base de datos | SQLite (v1) — migrar a PostgreSQL si se supera 1 VPS | Simplicidad para MVP local |
| Vector store (RAG del perfil de errores) | ChromaDB (embebido, local) | No requiere servicio externo |
| Frontend | React + Vite + TypeScript | |
| Comunicación en vivo | WebSocket (audio en chunks + eventos de texto) | Necesario para streaming STT→LLM→TTS |
| Cola de concurrencia | Cola en memoria (Redis si se escala a multi-proceso) | Ver sección 7 |

---

## 4. Modelos de datos

```
User
  id: UUID
  email: string
  password_hash: string
  created_at: datetime
  cefr_level: enum(A1,A2,B1,B2,C1,C2) | null   # se estima desde el primer turno, se refina tras cada sesión

Session
  id: UUID
  user_id: UUID (FK)
  scenario_id: UUID (FK)
  started_at: datetime
  ended_at: datetime | null
  transcript: JSON  # lista de Turn
  wpm_avg: float | null
  filler_word_count: int | null

Turn
  id: UUID
  session_id: UUID (FK)
  speaker: enum(user, tutor)
  text: string
  audio_duration_ms: int
  timestamp: datetime

ErrorEntry
  id: UUID
  user_id: UUID (FK)
  session_id: UUID (FK)
  category: enum(grammar, pronunciation, vocabulary, fluency)
  description: string        # ej. "confunde since/for"
  example_quote: string      # frase original del usuario
  correction: string
  frequency_count: int       # se incrementa si se repite el mismo patrón

Scenario
  id: UUID
  title: string
  system_prompt: string      # define el rol del tutor para este escenario
  cefr_target: enum(A1,A2,B1,B2,C1,C2)

Material
  id: UUID
  user_id: UUID (FK)
  filename: string
  file_type: enum(pdf, pptx)
  content_hash: string       # dedup: no re-indexar el mismo archivo
  created_at: datetime
```

---

## 5. Contratos de API

### REST

```
POST   /auth/register          { email, password } -> { user_id, token }
POST   /auth/login             { email, password } -> { token }
GET    /scenarios               -> [Scenario]
GET    /users/me/errors         -> [ErrorEntry]  # perfil de errores acumulado
GET    /users/me/sessions       -> [Session]     # historial
GET    /sessions/{id}/summary   -> { transcript, errors_detected, wpm_avg }
POST   /users/me/materials      multipart (pdf/pptx) -> { material_id, chunks }   # subir material propio (ver sec. 11)
GET    /users/me/materials      -> [Material]                                      # listar material del usuario
DELETE /users/me/materials/{id} -> 204                                            # eliminar material (y sus vectores)
```

### WebSocket — `/ws/session/{scenario_id}`

Protocolo de mensajes (JSON sobre WS, audio en binario separado):

```
Cliente -> Servidor:
  { type: "audio_chunk", data: <binary PCM16> }
  { type: "audio_end" }               # usuario terminó de hablar
  { type: "session_end" }

Servidor -> Cliente:
  { type: "transcript_partial", text: string }   # STT en vivo (opcional v1)
  { type: "transcript_final", text: string }
  { type: "tutor_text_chunk", text: string }     # streaming de la respuesta LLM
  { type: "tutor_audio_chunk", data: <binary> }  # streaming TTS
  { type: "queue_position", position: int, estimated_wait_s: int }  # si excede concurrencia (ver sec. 7)
  { type: "error", message: string }
```

---

## 6. Requisitos no funcionales (presupuesto de latencia)

| Etapa | Latencia objetivo |
|---|---|
| Audio usuario → texto (STT) | < 500ms tras `audio_end` |
| Primer token de respuesta del LLM | < 400ms tras texto disponible |
| Primer chunk de audio TTS | < 500ms tras primer texto del LLM |
| **Total percibido hasta primer audio de respuesta** | **< 1.5s** |

Generación LLM debe streamear por token, no esperar la respuesta completa antes de enviar al TTS.

---

## 7. Lógica de concurrencia y cola (obligatoria en v1)

- Config: `MAX_CONCURRENT_SESSIONS` (default: 2, ajustable por variable de entorno — ver tabla de referencia en `ARQUITECTURA.md` según hardware).
- Si se alcanza el máximo, nuevas conexiones WebSocket entran en cola FIFO en memoria.
- El cliente recibe `queue_position` cada vez que cambia su posición.
- Cuando se libera un slot, se activa la siguiente sesión en cola automáticamente.

---

## 8. Estructura de carpetas esperada

```
/backend
  /app
    /routers        (auth.py, scenarios.py, sessions.py, materials.py, ws.py)
    /services        (stt_service.py, llm_service.py, tts_service.py, error_detector.py, queue_manager.py, level_estimator.py)
    /models           (SQLAlchemy models según sección 4)
    /rag              (chroma setup, retrieval de perfil de errores y de material propio)
    /ingestion        (extracción de texto desde PDF/PPTX)
  /tests
/frontend
  /src
    /components
    /pages
    /hooks           (useVoiceSession.ts — maneja el WebSocket + audio)
/ARQUITECTURA.md
/SPEC.md
```

---

## 9. Criterios de aceptación por módulo (Definition of Done)

- **STT**: transcribe audio de prueba en inglés con acento no nativo con WER razonable; corre local sin llamadas externas.
- **LLM tutor**: mantiene el `system_prompt` del escenario durante toda la sesión; no rompe rol; responde en streaming (verificable por chunks recibidos vía WS).
- **TTS**: genera audio en streaming (no espera el texto completo); usa una de las voces fijas configuradas.
- **Detección de errores**: al finalizar una sesión, genera al menos una `ErrorEntry` si el usuario cometió errores gramaticales identificables; incrementa `frequency_count` si el patrón ya existía para ese usuario.
- **Cola de concurrencia**: al superar `MAX_CONCURRENT_SESSIONS`, la sesión N+1 recibe `queue_position` y no consume recursos de STT/LLM/TTS hasta ser activada.
- **RAG del perfil de errores**: el `system_prompt` enviado al LLM incluye un resumen de los 3-5 errores más frecuentes del usuario, recuperado del vector store, no del texto completo del historial.

---

## 10. Variables de entorno requeridas

```
OLLAMA_HOST=http://localhost:11434
OLLAMA_API_KEY=<key de ollama.com, opcional — si se define usa Ollama Cloud>
OLLAMA_MODEL=gemma4:31b
WHISPER_MODEL_PATH=./models/ggml-small.bin
KOKORO_VOICE_DEFAULT=<voz a definir>
MAX_CONCURRENT_SESSIONS=2
DATABASE_URL=sqlite:///./data/app.db
JWT_SECRET=<generar>
```

---

## 11. Modos de interacción y material propio

La sesión puede operar en distintos modos. Los escenarios fijos (sección 4) son el
modo por defecto; los demás se seleccionan según el escenario elegido y el nivel
detectado. Todo esto alimenta el mismo pipeline (Whisper/Ollama/Kokoro), la cola de
concurrencia, `ErrorEntry` y el RAG — no sustituye el stack existente, solo cambia
qué `system_prompt` se arma y cuándo.

| Modo | Para quién | Implementación |
|---|---|---|
| Escenario fijo (restaurante, entrevista) | Alguien con base (A2+) que quiere practicar un contexto concreto | Ya implementado: `Scenario.system_prompt` |
| Conversación libre | Alguien que no sabe qué practicar y quiere charlar sin guion | `Scenario` con `system_prompt` genérico, sin rol fijo; el tutor decide el registro según el nivel estimado |
| Principiante guiado | Alguien con nivel muy bajo | El tutor detecta nivel bajo y cambia de estrategia: vocabulario básico, repetición, permite responder en español sin penalizar |
| Code-switching | Cualquier usuario que se traba y responde en español | Capacidad transversal: el LLM reconoce español en el turno y responde con un empujón suave (`Try saying that in English — you can say...`) sin romper el flujo |
| Material propio (PDF/PPTX) | Alguien con clases o vocabulario específico | Extensión del RAG existente: se indexa el contenido subido en ChromaDB (colección separada) y se inyecta al `system_prompt` junto con el perfil de errores |

### 11.1 Estimación de nivel (`cefr_level`)

- Se estima desde el **primer turno** (no "tras la primera sesión") analizando léxico,
  complejidad sintáctica y errores con el LLM.
- Se actualiza tras cada sesión y se guarda en `User.cefr_level`.
- El `system_prompt` del modo libre y del principiante guiado usa este nivel.

### 11.2 Reglas de code-switching

- Si el turno del usuario es mayoritariamente en español (o mezclado), el tutor:
  1. No interrumpe ni castiga el español.
  2. Reformula en inglés la idea del usuario.
  3. Sugiere la frase en inglés para que el usuario la repita.
- No se registra como `ErrorEntry` el simple uso de español; solo si el usuario intentó
  la estructura en inglés y la dijo mal.

### 11.3 Material propio (RAG extendido)

- `POST /users/me/materials` acepta PDF/PPTX, extrae el texto, lo parte en chunks y lo
  indexa en ChromaDB en una colección `materials` con `user_id` en metadatos
  (distinta de `error_profiles`, que indexa errores).
- El `system_prompt` incluye un resumen del material más relevante al turno actual,
  además del perfil de errores (sección 9).
- `DELETE /users/me/materials/{id}` elimina la fila y sus vectores asociados.
