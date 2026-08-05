import { useEffect, useRef, useState } from 'react'
import { useVoiceSession } from '../hooks/useVoiceSession'

interface Props {
  scenarioId: string
  token: string
  activeMaterialsCount?: number
  onExit: () => void
}

const SCENARIO_TITLES: Record<string, string> = {
  job_interview: 'Entrevista de trabajo',
  restaurant: 'En el restaurante',
  free_chat: 'Conversación libre',
}

export default function ConversationPage({ scenarioId, token, activeMaterialsCount = 0, onExit }: Props) {
  const {
    connection,
    transcript,
    isListening,
    processing,
    error,
    queuePosition,
    waitEstimate,
    connect,
    disconnect,
    startRecording,
    stopRecording,
  } = useVoiceSession(scenarioId, token)

  const [pushToTalk, setPushToTalk] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const scrollRef = useRef<HTMLDivElement>(null)
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Conectar automáticamente al entrar a la sesión.
  useEffect(() => {
    const cleanup = connect()
    return cleanup
  }, [connect])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [transcript])

  // Temporizador de grabación.
  useEffect(() => {
    if (isListening) {
      timerRef.current = setInterval(() => {
        setRecordingSeconds((s) => s + 1)
      }, 1000)
    } else {
      if (timerRef.current) clearInterval(timerRef.current)
      setRecordingSeconds(0)
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [isListening])

  const active = connection === 'connected'
  const queued = connection === 'queued'

  const onStart = () => {
    if (!active) return
    connect()
    setPushToTalk(true)
    void startRecording()
  }

  const onStop = () => {
    setPushToTalk(false)
    stopRecording()
  }

  const onExitSession = () => {
    disconnect()
    onExit()
  }

  const statusLabel = () => {
    switch (connection) {
      case 'connected':
        return 'Conectado'
      case 'connecting':
        return 'Conectando…'
      case 'queued':
        return `En cola (#${queuePosition})`
      case 'error':
        return 'Error'
      case 'closed':
        return 'Cerrado'
      default:
        return 'Inactivo'
    }
  }

  const pttLabel = () => {
    if (queued) return `En cola… (#${queuePosition})`
    if (connection === 'connecting') return 'Conectando…'
    if (isListening) return 'Grabando'
    return active ? 'Hablar' : 'Esperando turno…'
  }

  return (
    <div className="session">
      <header className="session__header">
        <div className="session__header-left">
          <button className="session__back" onClick={onExitSession} aria-label="Salir">
            ←
          </button>
          <span className="session__title">
            {SCENARIO_TITLES[scenarioId] ?? 'Sesión'}
          </span>
          {activeMaterialsCount > 0 && (
            <span className="session__rag-badge" title="Tutor inteligente utilizando tu material de clase como contexto">
              📚 RAG Activo ({activeMaterialsCount})
            </span>
          )}
        </div>
        <span className={`status status--${connection}`}>{statusLabel()}</span>
      </header>

      {queued && (
        <div className="session__queue">
          <p>
            Hay conversaciones activas. Eres el <strong>#{queuePosition}</strong>{' '}
            en la cola
            {waitEstimate != null && <> · espera estimada {waitEstimate}s</>}.
          </p>
          <p className="session__queue-note">
            Tu turno comenzará automáticamente cuando se libere un espacio.
          </p>
        </div>
      )}

      <div className="session__transcript" ref={scrollRef}>
        {transcript.length === 0 && !queued && (
          <p className="session__hint">
            {active
              ? 'Pulsa y mantén el botón para hablar con tu tutor.'
              : 'Conectando con tu tutor…'}
          </p>
        )}
        {transcript.map((item, i) => (
          <div key={i} className={`bubble bubble--${item.speaker}`}>
            {item.text}
          </div>
        ))}

        {processing && (
          <div className="typing">
            <span className="typing__dot" />
            <span className="typing__dot" />
            <span className="typing__dot" />
            <span className="typing__text">Procesando tu audio…</span>
          </div>
        )}
      </div>

      {error && <div className="session__error">{error}</div>}

      <div className="session__controls">
        {isListening && (
          <div className="ptt-wave" aria-hidden="true">
            {Array.from({ length: 7 }).map((_, i) => (
              <span key={i} style={{ animationDelay: `${i * 0.12}s` }} />
            ))}
          </div>
        )}

        <button
          className={`ptt ${pushToTalk ? 'ptt--active' : ''} ${isListening ? 'ptt--recording' : ''}`}
          onPointerDown={onStart}
          onPointerUp={onStop}
          onPointerLeave={onStop}
          onPointerCancel={onStop}
          disabled={!active && !isListening}
        >
          <span className="ptt__label">{pttLabel()}</span>
          {isListening && (
            <span className="ptt__timer">
              {String(Math.floor(recordingSeconds / 60)).padStart(2, '0')}:
              {String(recordingSeconds % 60).padStart(2, '0')}
            </span>
          )}
        </button>

        <p className="session__controls-hint">
          {isListening
            ? 'Suelta el botón cuando termines'
            : active
              ? 'Pulsa y mantén para hablar'
              : ''}
        </p>
      </div>
    </div>
  )
}
