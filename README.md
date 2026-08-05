# KokoTalk 🗣️ — Asesor de Inglés Conversacional

Aplicación web para **practicar inglés hablado** mediante conversación de voz en
tiempo real con un tutor de IA. No es un chatbot: es un pipeline de voz completo
(STT → LLM → TTS) con streaming por WebSocket, diseñado para mejorar la **fluidez
oral**, no la gramática en papel.

> **Documentos de referencia** (lectura recomendada):
> - [`SPEC.md`](SPEC.md) — especificación técnica completa del producto.
> - [`ARQUITECTURA.md`](ARQUITECTURA.md) — arquitectura del pipeline y límites reales de concurrencia.

---

## El problema que resuelve

Millones de hispanohablantes estudian inglés con apps de gramática y vocabulario,
pero el **reto más difícil es hablar**: la fluidez oral se entrena conversando,
y hacerlo con una persona es caro, incómodo o no está disponible a demanda.

Los asistentes conversacionales existentes fallan en el caso de uso real:

- **Latencia**: esperar 5–10 segundos entre que hablas y oyes la respuesta rompe
  la conversación. Una conversación fluida exige < 1.5s de punta a punta.
- **Corrección diferida**: interrumpir al estudiante a mitad de frase rompe el
  flujo y el entrenamiento de fluidez. Los errores deben corregirse *después*.
- **Sin memoria del estudiante**: cada sesión empieza de cero; nadie recuerda que
  confundes *since/for* desde hace tres sesiones.
- **Rol y contexto**: practicar una entrevista laboral con un chatbot genérico no
  es lo mismo que con un "reclutador" que mantiene el rol durante toda la sesión.

**KokoTalk resuelve esto** con un pipeline de voz optimizado para latencia, un
tutor con rol de escenario, corrección diferida con seguimiento de errores entre
sesiones (RAG) y detección de code-switching para estudiantes que se traban en
español.

---

## Características

- 🎙️ **Conversación por voz en tiempo real**: mantén el botón para hablar; el
  tutor responde con audio por streaming.
- 🎭 **Escenarios con rol**: entrevista laboral, restaurante, conversación libre,
  etc. El tutor mantiene el personaje durante toda la sesión.
- 🛠️ **Corrección diferida**: al terminar cada turno el sistema detecta errores
  (gramática, vocabulario, pronunciación, fluidez) sin interrumpir la conversación.
- 🧠 **Memoria de errores (RAG)**: los errores frecuentes del estudiante se
  indexan en ChromaDB y se inyectan al prompt del tutor en sesiones futuras para
  que dé feedback contextualizado ("de nuevo confundiste since/for").
- 🇪🇸 **Code-switching**: si el estudiante responde en español, el tutor no lo
  regaña: reformula su idea en inglés y le sugiere la frase para repetirla.
- 📊 **Nivel CEFR auto-estimado**: se estima desde el primer turno y se ajusta
  sesión a sesión (A1 → C2).
- 📚 **Material propio (RAG extendido)**: sube tus PDF/PPTX de clases y el tutor
  los usa como contexto y vocabulario.
- 👥 **Cola de concurrencia**: si se supera el límite de sesiones simultáneas, los
  nuevos usuarios esperan en una cola FIFO con estimación de tiempo.
- 🎨 **Tema claro/oscuro** y diseño responsive.

---

## Arquitectura

### Pipeline de voz (en tiempo real)

```
 Usuario habla                Audio PCM16 por WebSocket
      │                              │
      ▼                              ▼
 ┌───────────┐   audio_chunk   ┌──────────────┐
 │  Microfono │ ──────────────▶ │    Backend   │
 └───────────┘                 │  (FastAPI)    │
                               │               │
                               │ 1. STT ─▶ texto (Groq whisper-large-v3-turbo,
                               │             fallback local faster-whisper small)
                               │ 2. LLM ─▶ respuesta streaming (Ollama Cloud
                               │             gemma4:31b, fallback local Ollama)
                               │ 3. TTS ─▶ audio (Groq Orpheus en inglés,
                               │             Kokoro-82M en español)
                               │               │
                               ▼               ▼
                     tutor_text_chunk    tutor_audio_chunk (binary)
```

Todo el flujo es **streaming por token**: el TTS comienza a hablar en cuanto llega
la primera frase completa del LLM, sin esperar la respuesta entera.

### Lógica de concurrencia

`MAX_CONCURRENT_SESSIONS` (default: 2) limita cuántas sesiones consumen recursos a
la vez. Al superarse, las conexiones nuevas entran en una cola FIFO en memoria y
reciben `queue_position` con el tiempo estimado. Cuando se libera un slot, la
siguiente sesión se activa automáticamente.

### Persistencia

| Dato | Dónde |
|---|---|
| Usuarios, sesiones, turnos, errores, escenarios, materiales | SQLite (SQLAlchemy 2.0) |
| Perfil de errores + material propio (embeddings) | ChromaDB (embebido, local) |
| Embeddings del RAG | Ollama local `nomic-embed-text` |

---

## Stack

| Capa | Tecnología | Modo |
|---|---|---|
| Backend | Python 3.10+ / FastAPI | Local |
| STT | Groq `whisper-large-v3-turbo` (nube) · fallback local faster-whisper `small` | Nube + local |
| LLM | Ollama Cloud `gemma4:31b` (nube) · fallback local vía `OLLAMA_HOST` | Nube + local |
| TTS | Groq `canopylabs/orpheus-v1-english` (inglés) · Kokoro-82M (español) | Nube + local |
| BD | SQLite (SQLAlchemy 2.0) | Local |
| Vector store | ChromaDB (embebido) | Local |
| Frontend | React 19 + Vite + TypeScript | Local |
| Comunicación | WebSocket (audio binario + eventos JSON) | — |

> Todos los componentes de nube tienen **fallback local**: si no configuras las
> API keys, el proyecto corre 100% local (con menor calidad y mayor latencia).
> Detalles y costos en [Servicios externos](#servicios-externos-costos-e-implicancias).

---

## Requisitos previos

- **Python 3.10+** y **Node.js 20+**
- **Ollama** corriendo en `http://localhost:11434` (necesario para los embeddings
  del RAG, aunque uses Ollama Cloud para el LLM):
  ```sh
  ollama pull nomic-embed-text
  ```
- **API keys opcionales** (mejoran STT, LLM y TTS):
  - Groq → https://console.groq.com/keys
  - Ollama Cloud → https://ollama.com/settings/keys

---

## Instalación

```sh
# 1. Backend
python -m venv backend/.venv
backend\.venv\Scripts\pip install -r backend\requirements.txt
#   Linux/macOS: backend/.venv/bin/pip install -r backend/requirements.txt

# 2. Configuración
cd backend
copy .env.example .env    # y editar al menos JWT_SECRET y las API keys
cd ..

# 3. Modelos locales (Whisper + Kokoro) — solo si no usarás Groq para STT/TTS
backend\.venv\Scripts\python scripts\download_models.py

# 4. Frontend
cd frontend
npm install
copy .env.example .env    # opcional, si el backend no corre en :8000
cd ..
```

---

## Arranque

```sh
# Backend (http://localhost:8000, docs interactivas en /docs)
cd backend
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# Frontend (http://localhost:5173) — en otra terminal
cd frontend
npm run dev
```

O directamente con el script para Windows: `.\scripts\dev.ps1`.

---

## Variables de entorno

Ver `backend/.env.example`. Las más relevantes:

| Variable | Default | Descripción |
|---|---|---|
| `GROQ_API_KEY` | *(vacío)* | STT en nube (whisper-large-v3-turbo) + TTS en inglés (Orpheus). Vacío = modo local |
| `GROQ_TTS_VOICE` | `troy` | Voz de Groq para las respuestas del tutor en inglés |
| `OLLAMA_HOST` | `http://localhost:11434` | Servidor de Ollama (LLM y embeddings locales) |
| `OLLAMA_API_KEY` | *(vacío)* | Si se define, el LLM usa Ollama Cloud |
| `OLLAMA_MODEL` | `gemma4:31b` | Modelo del tutor |
| `KOKORO_VOICE_DEFAULT` | `af_heart` | Voz local (español) |
| `EMBEDDING_MODEL` | `nomic-embed-text` | Embeddings del RAG (local) |
| `MAX_CONCURRENT_SESSIONS` | `2` | Límite de la cola de concurrencia |
| `DATABASE_URL` | `sqlite:///./data/app.db` | Base de datos |
| `JWT_SECRET` | `dev-secret-change-me` | **Cambiar en producción** |

> **⚠️ Seguridad**: `backend/.env`, `frontend/.env` y `feedback.txt` están en
> `.gitignore`. **Nunca subas las API keys al repositorio.**

---

## Tests

```sh
cd backend
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m unittest discover -s tests -p "test_*.py"
```

Tests de integración (requieren el backend corriendo y Ollama activo):

```sh
.venv\Scripts\python tests\integration_queue.py
.venv\Scripts\python tests\integration_rag.py
```

---

## Estructura del proyecto

```
kokotalk/
├── backend/
│   ├── app/
│   │   ├── routers/        # Auth, scenarios, sessions, materials, WebSocket
│   │   ├── services/       # STT, LLM, TTS, error_detector, queue_manager, code_switch, level_estimator
│   │   ├── models/         # SQLAlchemy: User, Session, Turn, ErrorEntry, Scenario, Material
│   │   ├── rag/            # ChromaDB: perfil de errores + material propio
│   │   ├── ingestion/      # Extracción de texto desde PDF/PPTX
│   │   ├── config.py       # Variables de entorno
│   │   ├── database.py     # SQLAlchemy setup
│   │   ├── security.py     # JWT + bcrypt
│   │   ├── schemas.py      # Pydantic schemas
│   │   └── main.py         # FastAPI app + precarga de modelos
│   ├── tests/              # Unit tests + integración + smokes
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── components/     # Brand, ThemeToggle
│   │   ├── pages/          # AuthPage, ConversationPage
│   │   ├── hooks/          # useVoiceSession (WebSocket + audio), useTheme
│   │   └── App.tsx
│   └── package.json
├── scripts/
│   ├── dev.ps1             # Arranca backend + frontend
│   └── download_models.py  # Descarga Whisper + Kokoro
├── SPEC.md                 # Especificación del producto
└── ARQUITECTURA.md         # Arquitectura y límites de concurrencia
```

---

## Servicios externos: costos e implicancias

> Todo tiene **fallback local**, pero la experiencia completa usa la nube. Lee
> esto antes de desplegar.

### 1. Groq — STT y TTS (inglés)

| Item | Detalle |
|---|---|
| Cuenta | Gratuita en https://console.groq.com |
| STT `whisper-large-v3-turbo` | $0.04 / hora de audio |
| TTS `orpheus-v1-english` | $22 / millón de caracteres |
| Idioma TTS | **Solo inglés** (por eso el español usa Kokoro local) |
| Rate limits | STT: 20 RPM / 2000 RPD · TTS: 10 RPM / 100 RPD |

**Estimación**: con un crédito inicial de $1 y uso de práctica (~30 min/día),
el TTS costaría ≈ $0.012/mes → el crédito dura años.

**Licencia del modelo Orpheus**: Apache-2.0 (incluye uso comercial). Al usarlo en
Groq hay que aceptar sus términos en el playground. Única restricción: **uso
ético** (no suplantar voces sin consentimiento). Un tutor de voz con voces fijas
está dentro de lo permitido.

**Privacidad**: por defecto Groq no retiene los audios (solo los usa en la
petición); puede retenerlos hasta 30 días para monitoreo de abuso. Se puede
activar **Zero Data Retention (ZDR)** gratis en
https://console.groq.com/settings/data-controls.

### 2. Ollama Cloud — LLM

| Item | Detalle |
|---|---|
| Cuenta | Gratuita en https://ollama.com |
| Modelo | `gemma4:31b` (equilibrio calidad/latencia del plan Free) |
| Plan Free | 1 modelo concurrente, uso ligero, se resetea cada 5 horas |
| Privacidad | Los prompts **no se loguean ni se entrenan** |

### 3. Qué es 100% local (sin keys, sin costo, sin datos externos)

- STT de respaldo (faster-whisper `small`), LLM de respaldo (Ollama local),
  TTS de respaldo (Kokoro), base de datos SQLite, ChromaDB y embeddings.

### 4. Resumen

| Capacidad | Con nube (recomendado) | Solo local |
|---|---|---|
| Transcripción STT | ~0.5–1s, fiel | ~4s, menos precisa |
| Voz del tutor en inglés | Natural (Orpheus) | Aceptable (Kokoro) |
| Costo | Céntimos/mes (uso normal) | $0 |
| Privacidad del audio | No retenido por defecto (ZDR opcional) | 100% local |

---

## Notas de despliegue (VPS)

- Con Ollama Cloud el LLM no consume recursos de la VPS y la latencia es baja
  (~1–2s). Sin cloud, en CPU local un modelo 7B soporta ~1–2 conversaciones
  fluidas (ver `ARQUITECTURA.md`).
- La cola de concurrencia es **en memoria**: funciona en un solo proceso. Para
  multi-proceso habría que migrarla a Redis (sección 7 de `SPEC.md`).
- La telemetría de ChromaDB está deshabilitada (`anonymized_telemetry=False`).

---

## Fuera de alcance (v1)

- No se entrena ningún modelo desde cero.
- No hay clonación de voz (Kokoro y Orpheus usan voces fijas predefinidas).
- No hay pagos/facturación integrados.
- Solo tutor de inglés (para hispanohablantes).
- Autenticación solo email + contraseña (sin Google/Apple).

---

## Licencia

Distribuido bajo [Apache License 2.0](LICENSE). Libre para uso comercial y
modificación.
