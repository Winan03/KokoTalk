import { useCallback, useRef, useState } from 'react'

export interface TranscriptItem {
  speaker: 'user' | 'tutor'
  text: string
}

export type ConnectionState = 'idle' | 'connecting' | 'connected' | 'queued' | 'closed' | 'error'

const WS_URL = import.meta.env.VITE_WS_URL ?? 'ws://localhost:8000'
const SAMPLE_RATE = 16000

/**
 * Hook que orquesta una sesión de voz: WebSocket + grabación de micrófono
 * (PCM16 16kHz) + reproducción del audio del tutor. Autenticado por token.
 */
export function useVoiceSession(scenarioId: string, token: string) {
  const wsRef = useRef<WebSocket | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const audioCtxRef = useRef<AudioContext | null>(null)
  const playbackCtxRef = useRef<AudioContext | null>(null)
  const audioQueueRef = useRef<Int16Array[]>([])
  const playingRef = useRef(false)
  const recordingRef = useRef(false)
  const flushAudioRef = useRef<(() => void) | null>(null)

  const [connection, setConnection] = useState<ConnectionState>('idle')
  const [transcript, setTranscript] = useState<TranscriptItem[]>([])
  const [isListening, setIsListening] = useState(false)
  const [processing, setProcessing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [queuePosition, setQueuePosition] = useState<number | null>(null)
  const [waitEstimate, setWaitEstimate] = useState<number | null>(null)
  const endSentRef = useRef(false)

  const transcriptRef = useRef<TranscriptItem[]>([])
  transcriptRef.current = transcript

  const appendTranscript = useCallback((item: TranscriptItem) => {
    // Updater PURO: no mutar el objeto `last` (que también vive en `prev`).
    // Con React StrictMode (dev), setTranscript se invoca dos veces con el
    // mismo prev; mutarlo hace que cada chunk se duplique.
    setTranscript((prev) => {
      const last = prev[prev.length - 1]
      if (last && last.speaker === item.speaker) {
        return [...prev.slice(0, -1), { ...last, text: last.text + item.text }]
      }
      return [...prev, { ...item }]
    })
  }, [])

  const playPcmQueue = useCallback(() => {
    if (!playbackCtxRef.current) return
    const ctx = playbackCtxRef.current
    if (playingRef.current) return
    if (audioQueueRef.current.length === 0) return

    playingRef.current = true
    const chunk = audioQueueRef.current.shift()!

    // Kokoro emite 24kHz; lo reproducimos a la frecuencia nativa del contexto.
    const buffer = ctx.createBuffer(1, chunk.length, 24000)
    const data = buffer.getChannelData(0)
    for (let i = 0; i < chunk.length; i++) data[i] = chunk[i] / 32768

    const source = ctx.createBufferSource()
    source.buffer = buffer
    source.connect(ctx.destination)
    source.onended = () => {
      playingRef.current = false
      playPcmQueue()
    }
    source.start()
  }, [])

  const enqueuePcm = useCallback(
    (pcm: Int16Array) => {
      if (!playbackCtxRef.current) {
        playbackCtxRef.current = new AudioContext()
      }
      audioQueueRef.current.push(pcm)
      if (playbackCtxRef.current.state === 'suspended') {
        void playbackCtxRef.current.resume()
      }
      playPcmQueue()
    },
    [playPcmQueue],
  )

  const connect = useCallback((): (() => void) => {
    // Si ya hay un WS abierto o en handshake, no crear otro (evita duplicar
    // el audio/streaming). Devuelve un no-op.
    if (
      wsRef.current &&
      wsRef.current.readyState < WebSocket.CLOSING
    ) {
      return () => {}
    }
    setConnection('connecting')
    setError(null)
    setTranscript([])

    const ws = new WebSocket(`${WS_URL}/ws/session/${scenarioId}?token=${encodeURIComponent(token)}`)
    ws.binaryType = 'arraybuffer'
    wsRef.current = ws

    // Si el socket se cierra de forma intencional (cleanup del efecto o
    // reconnect), no debe disparar onerror/onclose que alteren el estado.
    let intentional = false

    ws.onopen = () => {
      if (wsRef.current !== ws || intentional) return
      setConnection('connected')
    }

    ws.onmessage = (event) => {
      if (wsRef.current !== ws || intentional) return
      if (typeof event.data === 'string') {
        const msg = JSON.parse(event.data)
        switch (msg.type) {
          case 'transcript_final':
            setProcessing(false)
            appendTranscript({ speaker: 'user', text: msg.text })
            break
          case 'tutor_text_chunk':
            setProcessing(false)
            appendTranscript({ speaker: 'tutor', text: msg.text })
            break
          case 'queue_position':
            setQueuePosition(msg.position)
            setWaitEstimate(msg.estimated_wait_s)
            setConnection(msg.position === 0 ? 'connected' : 'queued')
            break
          case 'error':
            setProcessing(false)
            setError(msg.message)
            break
        }
      } else {
        const arr = new Uint8Array(event.data)
        const pcm = new Int16Array(
          arr.buffer,
          arr.byteOffset,
          arr.byteLength / Int16Array.BYTES_PER_ELEMENT,
        )
        enqueuePcm(pcm)
      }
    }

    ws.onerror = () => {
      if (wsRef.current !== ws || intentional) return
      setConnection('error')
      setError('Error de conexión con el servidor')
    }

    ws.onclose = () => {
      if (intentional) {
        if (wsRef.current === ws) wsRef.current = null
        return
      }
      if (wsRef.current !== ws) return
      setConnection('closed')
      wsRef.current = null
    }

    return () => {
      intentional = true
      ws.close()
    }
  }, [scenarioId, token, appendTranscript, enqueuePcm])

  const disconnect = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.send(JSON.stringify({ type: 'session_end' }))
      wsRef.current.close()
      wsRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close()
      audioCtxRef.current = null
    }
    if (playbackCtxRef.current) {
      void playbackCtxRef.current.close()
      playbackCtxRef.current = null
    }
    audioQueueRef.current = []
    setConnection('closed')
    setIsListening(false)
  }, [])

  // Inicia/para la grabación. En Fase 1 usamos push-to-talk:
  // el usuario mantiene pulsado el botón.
  const startRecording = useCallback(async () => {
    if (recordingRef.current) return
    endSentRef.current = false
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream

      const ctx = new AudioContext()
      audioCtxRef.current = ctx
      const source = ctx.createMediaStreamSource(stream)

      // Downsample a 16kHz mono con interpolación lineal de alto rendimiento (evita aliasing y recolocaciones de memoria masivas).
      const processor = ctx.createScriptProcessor(4096, 1, 1)
      const inputSampleRate = ctx.sampleRate
      const outputSampleRate = SAMPLE_RATE
      const bufferSize = 4096
      let writeIndex = 0
      const outputBuffer = new Int16Array(bufferSize)
      let lastSampleRatioVar = 0.0

      const flush = () => {
        if (writeIndex > 0) {
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(outputBuffer.slice(0, writeIndex).buffer)
          }
          writeIndex = 0
        }
      }

      processor.onaudioprocess = (e) => {
        if (!recordingRef.current) return
        const input = e.inputBuffer.getChannelData(0)
        const ratio = inputSampleRate / outputSampleRate
        
        let sourceIndex = lastSampleRatioVar
        while (sourceIndex < input.length) {
          const idx = Math.floor(sourceIndex)
          const fraction = sourceIndex - idx
          
          const s0 = input[idx]
          const s1 = (idx + 1 < input.length) ? input[idx + 1] : s0
          const sample = s0 + fraction * (s1 - s0)
          
          const int16 = Math.max(-32768, Math.min(32767, sample * 32767))
          outputBuffer[writeIndex++] = int16
          
          if (writeIndex >= bufferSize) {
            if (wsRef.current?.readyState === WebSocket.OPEN) {
              wsRef.current.send(outputBuffer.slice(0, writeIndex).buffer)
            }
            writeIndex = 0
          }
          
          sourceIndex += ratio
        }
        lastSampleRatioVar = sourceIndex - input.length
      }

      processor.connect(ctx.destination)
      source.connect(processor)
      recordingRef.current = true
      setIsListening(true)
      flushAudioRef.current = flush
    } catch {
      setError('No se pudo acceder al micrófono')
    }
  }, [])

  const stopRecording = useCallback(() => {
    if (!recordingRef.current) return
    recordingRef.current = false
    setIsListening(false)
    // Enviar el audio residual acumulado antes de cerrar.
    flushAudioRef.current?.()
    flushAudioRef.current = null
    if (audioCtxRef.current) {
      void audioCtxRef.current.close()
      audioCtxRef.current = null
    }
    // Enviar audio_end una sola vez por grabación: onPointerUp,
    // onPointerLeave y onPointerCancel pueden dispararse todos.
    if (!endSentRef.current) {
      endSentRef.current = true
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'audio_end' }))
        setProcessing(true)
      }
    }
  }, [])

  return {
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
  }
}
