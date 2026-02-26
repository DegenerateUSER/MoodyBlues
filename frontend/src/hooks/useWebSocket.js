import { useRef, useState, useCallback, useEffect } from 'react'

/**
 * Custom hook that manages the WebSocket connection to the MoodyBlues backend.
 * Handles audio recording, playback, text commands, and all WS message types.
 */
export default function useWebSocket() {
  const wsRef = useRef(null)
  const audioCtxRef = useRef(null)
  const workletRef = useRef(null)
  const sourceRef = useRef(null)
  const streamRef = useRef(null)
  const audioBufferRef = useRef([])
  const preRollRef = useRef([])

  const [status, setStatus] = useState('disconnected') // disconnected | connecting | listening | recording | processing | speaking
  const [messages, setMessages] = useState([])
  const [isConnected, setIsConnected] = useState(false)
  const [isSpeechActive, setIsSpeechActive] = useState(false)

  // Get or create session ID
  const getSessionId = useCallback(() => {
    let sid = localStorage.getItem('moodyblues_session_id')
    if (!sid) {
      sid = crypto.randomUUID()
      localStorage.setItem('moodyblues_session_id', sid)
    }
    return sid
  }, [])

  // ──────────── Connect ────────────
  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return

    const sessionId = getSessionId()
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const host = window.location.host
    const ws = new WebSocket(`${protocol}//${host}/ws?session_id=${sessionId}`)
    ws.binaryType = 'arraybuffer'

    ws.onopen = () => {
      setIsConnected(true)
      setStatus('listening')
    }

    ws.onclose = () => {
      setIsConnected(false)
      setStatus('disconnected')
      stopMic()
    }

    ws.onerror = () => {
      setIsConnected(false)
      setStatus('disconnected')
    }

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        // Audio data — accumulate for playback
        audioBufferRef.current.push(new Uint8Array(event.data))
        return
      }

      try {
        const data = JSON.parse(event.data)
        handleMessage(data)
      } catch {
        // ignore non-JSON
      }
    }

    wsRef.current = ws
  }, [getSessionId])

  // ──────────── Handle incoming messages ────────────
  const handleMessage = useCallback((data) => {
    switch (data.type) {
      case 'status':
        setStatus(data.status)
        break

      case 'transcript':
        // User's speech was transcribed
        addMessage('user', data.text)
        break

      case 'response':
        // Agent's text response
        addMessage('assistant', data.text)
        break

      case 'audio_start':
        audioBufferRef.current = []
        break

      case 'audio_end':
        playAudio()
        break

      case 'error':
        addMessage('error', data.message)
        break

      default:
        break
    }
  }, [])

  // ──────────── Message management ────────────
  const addMessage = useCallback((role, content) => {
    setMessages((prev) => [
      ...prev,
      { id: Date.now() + Math.random(), role, content, timestamp: new Date() },
    ])
  }, [])

  const clearMessages = useCallback(() => {
    setMessages([])
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'clear' }))
    }
  }, [])

  // ──────────── Send text command ────────────
  const sendText = useCallback(
    (text) => {
      if (!text.trim() || wsRef.current?.readyState !== WebSocket.OPEN) return
      addMessage('user', text)
      wsRef.current.send(JSON.stringify({ type: 'text', text }))
    },
    [addMessage],
  )

  // ──────────── Audio Playback ────────────
  const playAudio = useCallback(async () => {
    if (audioBufferRef.current.length === 0) return

    try {
      // Concatenate all audio chunks
      const totalLen = audioBufferRef.current.reduce((s, b) => s + b.length, 0)
      const combined = new Uint8Array(totalLen)
      let offset = 0
      for (const chunk of audioBufferRef.current) {
        combined.set(chunk, offset)
        offset += chunk.length
      }
      audioBufferRef.current = []

      // Decode and play
      const actx = new AudioContext()
      const decoded = await actx.decodeAudioData(combined.buffer)
      const src = actx.createBufferSource()
      src.buffer = decoded
      src.connect(actx.destination)
      src.onended = () => {
        setStatus('listening')
      }
      src.start()
    } catch (e) {
      console.error('Audio playback error:', e)
      setStatus('listening')
    }
  }, [])

  // ──────────── Mic Control ────────────
  const startMic = useCallback(async () => {
    if (wsRef.current?.readyState !== WebSocket.OPEN) return

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 48000,
          echoCancellation: true,
          noiseSuppression: true,
        },
      })
      streamRef.current = stream

      const actx = new AudioContext({ sampleRate: 48000 })
      audioCtxRef.current = actx

      await actx.audioWorklet.addModule('/static/audio-processor.js')
      const source = actx.createMediaStreamSource(stream)
      sourceRef.current = source

      const worklet = new AudioWorkletNode(actx, 'pcm-processor')
      workletRef.current = worklet

      worklet.port.onmessage = (e) => {
        const { type } = e.data

        if (type === 'audio') {
          const pcm = e.data.buffer
          // Buffer for pre-roll
          preRollRef.current.push(pcm)
          if (preRollRef.current.length > 8) preRollRef.current.shift()

          if (isSpeechActive && wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(pcm)
          }
        } else if (type === 'speech_start') {
          setIsSpeechActive(true)
          setStatus('recording')

          // Send pre-roll buffer
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            for (const buf of preRollRef.current) {
              wsRef.current.send(buf)
            }
          }
          preRollRef.current = []

          // If agent is speaking, interrupt
          if (status === 'speaking') {
            wsRef.current?.send(JSON.stringify({ type: 'interrupt' }))
          }
        } else if (type === 'speech_end') {
          setIsSpeechActive(false)
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ type: 'audio_end' }))
          }
        }
      }

      source.connect(worklet)
      worklet.connect(actx.destination)
      setStatus('listening')
    } catch (e) {
      console.error('Mic error:', e)
    }
  }, [status, isSpeechActive])

  const stopMic = useCallback(() => {
    workletRef.current?.disconnect()
    sourceRef.current?.disconnect()
    audioCtxRef.current?.close()
    streamRef.current?.getTracks().forEach((t) => t.stop())
    workletRef.current = null
    sourceRef.current = null
    audioCtxRef.current = null
    streamRef.current = null
    setIsSpeechActive(false)
  }, [])

  // ──────────── Disconnect ────────────
  const disconnect = useCallback(() => {
    stopMic()
    wsRef.current?.close()
    wsRef.current = null
  }, [stopMic])

  // Cleanup on unmount
  useEffect(() => {
    return () => disconnect()
  }, [disconnect])

  return {
    status,
    messages,
    isConnected,
    isSpeechActive,
    connect,
    disconnect,
    sendText,
    startMic,
    stopMic,
    clearMessages,
  }
}
