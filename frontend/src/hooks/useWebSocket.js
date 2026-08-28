import { useCallback, useEffect, useRef, useState } from 'react'
import { authenticatedSession, tenantFor } from '../supabase'

const MAX_SOCKET_BUFFER = 256 * 1024
const PRE_ROLL_CHUNKS = 15

export default function useWebSocket() {
  const wsRef = useRef(null)
  const connectRef = useRef(null)
  const reconnectRef = useRef(null)
  const heartbeatRef = useRef(null)
  const approvalTimerRef = useRef(null)
  const shouldReconnectRef = useRef(true)
  const connectingRef = useRef(false)
  const reconnectAttemptsRef = useRef(0)
  const generationRef = useRef(0)
  const captureContextRef = useRef(null)
  const playbackContextRef = useRef(null)
  const playbackSourceRef = useRef(null)
  const playbackRef = useRef(null)
  const workletRef = useRef(null)
  const mediaSourceRef = useRef(null)
  const streamRef = useRef(null)
  const preRollRef = useRef([])
  const speechActiveRef = useRef(false)
  const statusRef = useRef('disconnected')

  const [status, setStatus] = useState('disconnected')
  const [messages, setMessages] = useState([])
  const [isConnected, setIsConnected] = useState(false)
  const [isSpeechActive, setIsSpeechActive] = useState(false)
  const [micActive, setMicActive] = useState(false)
  const [pendingApproval, setPendingApproval] = useState(null)

  const updateStatus = useCallback((value) => {
    statusRef.current = value
    setStatus(value)
  }, [])

  const addMessage = useCallback((role, content) => {
    setMessages((previous) => [
      ...previous.slice(-199),
      {
        id: crypto.randomUUID(),
        role,
        content,
        timestamp: new Date(),
      },
    ])
  }, [])

  const stopPlayback = useCallback((resetStatus = true) => {
    try {
      playbackSourceRef.current?.stop()
    } catch {
      // Source may already be stopped.
    }
    playbackSourceRef.current = null
    const playback = playbackRef.current
    if (playback) {
      playback.audio?.pause()
      if (playback.url) URL.revokeObjectURL(playback.url)
    }
    playbackRef.current = null
    if (resetStatus) {
      updateStatus(statusRef.current === 'disconnected' ? 'disconnected' : 'listening')
    }
  }, [updateStatus])

  const pumpMediaSource = useCallback(() => {
    const playback = playbackRef.current
    if (!playback?.sourceBuffer || playback.sourceBuffer.updating) return
    if (playback.queue.length) {
      playback.sourceBuffer.appendBuffer(playback.queue.shift())
      playback.audio.play().catch((error) => {
        if (
          playbackRef.current === playback &&
          !playback.playErrorShown
        ) {
          playback.playErrorShown = true
          addMessage(
            'error',
            error.name === 'NotAllowedError'
              ? 'Browser blocked audio. Click the mic or page, then try again.'
              : 'Audio playback failed',
          )
        }
      })
    } else if (
      playback.ended &&
      playback.mediaSource.readyState === 'open'
    ) {
      playback.mediaSource.endOfStream()
    }
  }, [addMessage])

  const startPlaybackStream = useCallback(() => {
    stopPlayback(false)
    if (window.MediaSource?.isTypeSupported('audio/mpeg')) {
      const mediaSource = new MediaSource()
      const audio = new Audio()
      const url = URL.createObjectURL(mediaSource)
      const playback = {
        audio,
        mediaSource,
        sourceBuffer: null,
        queue: [],
        fallback: [],
        ended: false,
        url,
      }
      playbackRef.current = playback
      audio.src = url
      audio.onended = () => updateStatus('listening')
      mediaSource.addEventListener(
        'sourceopen',
        () => {
          if (playbackRef.current !== playback) return
          playback.sourceBuffer = mediaSource.addSourceBuffer('audio/mpeg')
          playback.sourceBuffer.addEventListener('updateend', pumpMediaSource)
          pumpMediaSource()
        },
        { once: true },
      )
      return
    }
    playbackRef.current = { fallback: [], queue: [], ended: false }
  }, [pumpMediaSource, stopPlayback, updateStatus])

  const appendAudio = useCallback(
    (buffer) => {
      const playback = playbackRef.current
      if (!playback) return
      const chunk = new Uint8Array(buffer)
      if (playback.mediaSource) {
        playback.queue.push(chunk)
        pumpMediaSource()
      } else {
        playback.fallback.push(chunk)
      }
    },
    [pumpMediaSource],
  )

  const finishAudio = useCallback(async () => {
    const playback = playbackRef.current
    if (!playback) return
    playback.ended = true
    if (playback.mediaSource) {
      pumpMediaSource()
      return
    }
    const chunks = playback.fallback
    const length = chunks.reduce((total, chunk) => total + chunk.length, 0)
    if (!length) return
    const combined = new Uint8Array(length)
    let offset = 0
    for (const chunk of chunks) {
      combined.set(chunk, offset)
      offset += chunk.length
    }
    try {
      const context =
        playbackContextRef.current ||
        (playbackContextRef.current = new AudioContext())
      await context.resume()
      if (playbackRef.current !== playback) return
      const decoded = await context.decodeAudioData(combined.buffer)
      if (playbackRef.current !== playback) return
      const source = context.createBufferSource()
      source.buffer = decoded
      source.connect(context.destination)
      source.onended = () => updateStatus('listening')
      playbackSourceRef.current = source
      source.start()
    } catch {
      addMessage('error', 'Audio playback failed')
      updateStatus('listening')
    }
  }, [addMessage, pumpMediaSource, updateStatus])

  const handleMessage = useCallback(
    (data) => {
      switch (data.type) {
        case 'status':
          updateStatus(data.status)
          break
        case 'transcript':
          addMessage('user', data.text)
          break
        case 'response':
          addMessage('assistant', data.text)
          break
        case 'audio_start':
          startPlaybackStream()
          break
        case 'audio_end':
          finishAudio()
          break
        case 'audio_cancel':
          stopPlayback()
          break
        case 'approval_required': {
          clearTimeout(approvalTimerRef.current)
          setPendingApproval({ ...data, submitting: false })
          const expiresIn = Math.max(0, new Date(data.expires_at).getTime() - Date.now())
          approvalTimerRef.current = setTimeout(() => {
            setPendingApproval(null)
            addMessage('error', 'Azure approval expired')
          }, expiresIn)
          break
        }
        case 'approval_result':
          clearTimeout(approvalTimerRef.current)
          setPendingApproval(null)
          if (['rejected', 'expired', 'cancelled'].includes(data.status)) {
            addMessage(
              data.status === 'expired' ? 'error' : 'system',
              data.status === 'expired'
                ? 'Azure approval expired'
                : data.status === 'cancelled'
                  ? 'Azure approval cancelled'
                  : 'Azure operation rejected',
            )
          } else if (data.status === 'busy') {
            addMessage('error', data.message || 'Azure operation capacity is full')
          }
          break
        case 'cleared':
          setMessages([])
          setPendingApproval(null)
          break
        case 'error':
          addMessage('error', data.message || 'Request failed')
          break
        default:
          break
      }
    },
    [addMessage, finishAudio, startPlaybackStream, stopPlayback, updateStatus],
  )

  const stopMic = useCallback(() => {
    if (
      speechActiveRef.current &&
      wsRef.current?.readyState === WebSocket.OPEN
    ) {
      wsRef.current.send(JSON.stringify({ type: 'discard_audio' }))
    }
    workletRef.current?.port?.close()
    workletRef.current?.disconnect()
    mediaSourceRef.current?.disconnect()
    streamRef.current?.getTracks().forEach((track) => track.stop())
    captureContextRef.current?.close()
    workletRef.current = null
    mediaSourceRef.current = null
    streamRef.current = null
    captureContextRef.current = null
    preRollRef.current = []
    speechActiveRef.current = false
    setIsSpeechActive(false)
    setMicActive(false)
  }, [])

  const connect = useCallback(async () => {
    if (
      connectingRef.current ||
      wsRef.current?.readyState === WebSocket.OPEN ||
      wsRef.current?.readyState === WebSocket.CONNECTING
    ) {
      return
    }
    connectingRef.current = true
    shouldReconnectRef.current = true
    updateStatus('connecting')
    const generation = ++generationRef.current
    try {
      const session = await authenticatedSession()
      if (
        generation !== generationRef.current ||
        !shouldReconnectRef.current
      ) {
        return
      }
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const url = new URL(`${protocol}//${window.location.host}/ws`)
      url.searchParams.set('tenant_id', tenantFor(session))
      const socket = new WebSocket(url, ['bearer', session.access_token])
      socket.binaryType = 'arraybuffer'
      wsRef.current = socket
      socket.onopen = () => {
        if (generation !== generationRef.current) return
        setIsConnected(true)
        reconnectAttemptsRef.current = 0
        updateStatus('listening')
        clearInterval(heartbeatRef.current)
        heartbeatRef.current = setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: 'ping' }))
          }
        }, 60_000)
      }
      socket.onmessage = (event) => {
        if (generation !== generationRef.current) return
        if (event.data instanceof ArrayBuffer) appendAudio(event.data)
        else {
          try {
            handleMessage(JSON.parse(event.data))
          } catch {
            addMessage('error', 'Invalid server response')
          }
        }
      }
      socket.onerror = () => {
        if (generation === generationRef.current) addMessage('error', 'Connection failed')
      }
      socket.onclose = (event) => {
        if (generation !== generationRef.current) return
        if (wsRef.current === socket) wsRef.current = null
        setIsConnected(false)
        setPendingApproval(null)
        clearInterval(heartbeatRef.current)
        stopMic()
        stopPlayback()
        updateStatus('disconnected')
        if (
          shouldReconnectRef.current &&
          [1006, 1012, 4401].includes(event.code)
        ) {
          const attempt = reconnectAttemptsRef.current
          if (attempt < 5) {
            reconnectAttemptsRef.current += 1
            const delay = Math.min(30_000, 1_000 * 2 ** attempt)
            clearTimeout(reconnectRef.current)
            reconnectRef.current = setTimeout(
              () => connectRef.current?.(),
              delay + Math.random() * 500,
            )
          } else {
            addMessage('error', 'Connection retry limit reached')
          }
        }
      }
    } catch (error) {
      addMessage('error', error.message || 'Authentication failed')
      updateStatus('disconnected')
    } finally {
      if (generation === generationRef.current) connectingRef.current = false
    }
  }, [
    addMessage,
    appendAudio,
    handleMessage,
    stopMic,
    stopPlayback,
    updateStatus,
  ])

  const sendText = useCallback(
    (text) => {
      if (!text.trim() || wsRef.current?.readyState !== WebSocket.OPEN) return
      addMessage('user', text)
      wsRef.current.send(JSON.stringify({ type: 'text', text }))
    },
    [addMessage],
  )

  const startMic = useCallback(async () => {
    if (wsRef.current?.readyState !== WebSocket.OPEN || micActive) return false
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      })
      const context = new AudioContext()
      await context.audioWorklet.addModule('/static/audio-processor.js')
      await context.resume()
      const source = context.createMediaStreamSource(stream)
      const worklet = new AudioWorkletNode(context, 'audio-capture-processor')
      streamRef.current = stream
      captureContextRef.current = context
      mediaSourceRef.current = source
      workletRef.current = worklet

      worklet.port.onmessage = ({ data }) => {
        const socket = wsRef.current
        if (data.type === 'audio') {
          if (speechActiveRef.current && socket?.readyState === WebSocket.OPEN) {
            if (socket.bufferedAmount > MAX_SOCKET_BUFFER) {
              stopMic()
              addMessage('error', 'Network is too slow for live audio')
              return
            }
            socket.send(data.buffer)
          } else {
            preRollRef.current.push(data.buffer)
            if (preRollRef.current.length > PRE_ROLL_CHUNKS) preRollRef.current.shift()
          }
          return
        }
        if (data.type !== 'vad') return
        if (data.event === 'speech_start') {
          stopPlayback()
          socket?.send(JSON.stringify({ type: 'speech_start' }))
          speechActiveRef.current = true
          setIsSpeechActive(true)
          updateStatus('recording')
          for (const chunk of preRollRef.current) socket?.send(chunk)
          preRollRef.current = []
        } else if (data.event === 'speech_end') {
          speechActiveRef.current = false
          setIsSpeechActive(false)
          preRollRef.current = []
          socket?.send(JSON.stringify({ type: 'audio_end' }))
        }
      }
      source.connect(worklet)
      worklet.connect(context.destination)
      setMicActive(true)
      updateStatus('listening')
      return true
    } catch (error) {
      stopMic()
      addMessage('error', error.message || 'Microphone access failed')
      return false
    }
  }, [addMessage, micActive, stopMic, stopPlayback, updateStatus])

  const clearMessages = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'clear' }))
    }
  }, [])

  const decideApproval = useCallback((approve) => {
    if (
      !pendingApproval ||
      pendingApproval.submitting ||
      wsRef.current?.readyState !== WebSocket.OPEN
    ) {
      return
    }
    clearTimeout(approvalTimerRef.current)
    setPendingApproval((current) => ({ ...current, submitting: true }))
    wsRef.current.send(
      JSON.stringify({
        type: 'approval_decision',
        id: pendingApproval.id,
        approve,
      }),
    )
  }, [pendingApproval])

  const disconnect = useCallback(() => {
    shouldReconnectRef.current = false
    connectingRef.current = false
    clearTimeout(reconnectRef.current)
    clearInterval(heartbeatRef.current)
    clearTimeout(approvalTimerRef.current)
    generationRef.current += 1
    stopMic()
    stopPlayback()
    wsRef.current?.close()
    wsRef.current = null
    setPendingApproval(null)
    setIsConnected(false)
    updateStatus('disconnected')
  }, [stopMic, stopPlayback, updateStatus])

  useEffect(() => {
    connectRef.current = connect
  }, [connect])

  useEffect(() => () => disconnect(), [disconnect])

  return {
    status,
    messages,
    isConnected,
    isSpeechActive,
    micActive,
    pendingApproval,
    connect,
    disconnect,
    sendText,
    startMic,
    stopMic,
    clearMessages,
    decideApproval,
  }
}
