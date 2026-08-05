# Arquitectura del Asesor de Inglés — Pipeline 100% Local

Este documento describe la arquitectura de despliegue local (self-hosted), sus límites reales de concurrencia, y qué debe cambiar quien quiera escalarlo más allá de un uso personal/pequeño.

---

## 1. Visión general del pipeline

```
Usuario habla
   │
   ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Whisper     │ ──▶ │  Ollama LLM  │ ──▶ │   Kokoro    │
│  (STT)       │     │  (tutor)     │     │   (TTS)     │
└─────────────┘     └──────────────┘     └─────────────┘
   │                                              │
   texto usuario                          audio respuesta
```

- **STT — Whisper (whisper.cpp)**: transcribe el audio del usuario a texto.
- **LLM — Ollama**: genera la respuesta del tutor. Corre local, sin API key, sin costo por token.
- **TTS — Kokoro-82M**: convierte la respuesta en audio con voces predefinidas (no clona voces, usa un set fijo).

Todo corre en la misma VPS. No depende de proveedores externos de pago para el path en tiempo real.

---

## 2. Presupuesto de recursos (referencia: VPS 8GB RAM)

| Componente | RAM aprox. | Notas |
|---|---|---|
| SO + backend (orquestador, colas) | ~1 GB | |
| Whisper (`small.en` o `base.en`) | ~0.5–1 GB | |
| Kokoro (TTS) | ~0.5 GB | |
| LLM (Ollama, Q4_K_M) | ~4.5–6 GB | ver tabla de modelos abajo |

### Elección del modelo LLM

La cuantización Q4_K_M pierde menos del 1-3% de calidad frente al modelo sin cuantizar — **no es el cuello de botella**. El cuello de botella real es el **tamaño del modelo**:

| Modelo | RAM (Q4_K_M) | Calidad conversacional | Recomendado si... |
|---|---|---|---|
| 3B (Llama 3.2 3B, Qwen2.5 3B) | ~2–3 GB | Básica, funcional | Priorizas más conversaciones simultáneas |
| 7-8B (Qwen2.5 7B, Llama 3.1 8B) | ~4.5 GB | Notablemente mejor | Priorizas calidad de conversación (recomendado) |

---

## 3. Límite real de concurrencia: CPU, no RAM

El factor que determina cuántas conversaciones simultáneas se sienten "fluidas" es la **velocidad de generación de tokens del LLM comparada con la velocidad natural del habla** (~3-4 tokens/segundo). Mientras el LLM genere por encima de ese umbral, el streaming hacia el TTS se siente en tiempo real.

En una VPS de 4 vCPUs / 8GB:

| Modelo | Conversaciones simultáneas fluidas |
|---|---|
| 7-8B Q4_K_M | ~1–2 |
| 3B Q4_K_M | ~3–4 |

**Regla práctica**: divide el rendimiento (tokens/seg) entre el número de conversaciones activas. Si el resultado cae por debajo de ~4 tok/seg por conversación, el usuario empieza a notar pausas.

---

## 4. Solución puente: cola de espera

Antes de invertir en más hardware, una cola simple resuelve el problema para volúmenes bajos/medios:

- Si ya hay N conversaciones activas (el máximo que tu hardware sostiene con fluidez), los nuevos usuarios esperan unos segundos en cola en vez de degradar la experiencia de todos.
- Es preferible a que todas las conversaciones se vuelvan lentas a la vez.

---

## 5. ⚠️ Nota para quien despliega esto (open source)

**Este proyecto está diseñado para correr en una sola VPS con recursos limitados, y por diseño soporta pocas conversaciones simultáneas con fluidez (ver tabla arriba).**

Si vas a usarlo con más de un puñado de usuarios concurrentes, tienes tres caminos — y todos implican invertir en algo:

1. **Más vCPUs en la misma VPS** — escala linealmente pero tiene techo (una sola máquina).
2. **GPU dedicada** (local o en la nube, ej. RunPod/Modal por hora) — el salto más grande en throughput; el LLM deja de ser el cuello de botella.
3. **Fallback híbrido a un proveedor de pago barato** (ej. DeepInfra, ~$0.02–0.06 por millón de tokens) para absorber el excedente cuando la cola local se satura, sin migrar todo el sistema.

**No hay forma de tener alta concurrencia gratis en una sola VPS de CPU.** Si tu caso de uso crece, la inversión es proporcional a cuántas conversaciones simultáneas sin pausas quieres garantizar — no hay atajo alrededor de eso.

---

## 6. Checklist antes de escalar

- [ ] Medir tokens/seg reales de tu modelo en tu hardware (no asumir las cifras de referencia)
- [ ] Confirmar vCPUs disponibles y si hay hyperthreading
- [ ] Decidir el umbral de cola (cuántos usuarios esperan antes de saturar)
- [ ] Definir el punto de disparo para migrar a GPU o fallback híbrido (ej. "cuando la cola promedia más de X segundos de espera")
