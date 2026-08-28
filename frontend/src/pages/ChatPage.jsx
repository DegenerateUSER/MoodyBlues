import { useState, useRef, useEffect } from 'react'
import useWebSocket from '../hooks/useWebSocket'
import { HiMicrophone, HiPaperAirplane, HiTrash, HiStop } from 'react-icons/hi2'

const STATUS_LABELS = {
  disconnected: { text: 'Disconnected', color: 'badge-error' },
  connecting: { text: 'Connecting…', color: 'badge-warning' },
  listening: { text: 'Listening', color: 'badge-success' },
  recording: { text: 'Recording', color: 'badge-error' },
  processing: { text: 'Processing…', color: 'badge-warning' },
  speaking: { text: 'Speaking', color: 'badge-info' },
}

export default function ChatPage() {
  const {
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
  } = useWebSocket()

  const [input, setInput] = useState('')
  const messagesEndRef = useRef(null)

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Connect on mount
  useEffect(() => {
    connect()
  }, [connect])

  const handleSend = (e) => {
    e.preventDefault()
    if (!input.trim()) return
    sendText(input)
    setInput('')
  }

  const toggleMic = async () => {
    if (micActive) {
      stopMic()
    } else {
      await startMic()
    }
  }

  const statusInfo = STATUS_LABELS[status] || STATUS_LABELS.disconnected

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-base-300 bg-base-200/50">
        <div className="flex items-center gap-3">
          <h2 className="text-lg font-semibold">Chat</h2>
          <div className={`badge badge-sm ${statusInfo.color}`}>
            {statusInfo.text}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {!isConnected ? (
            <button className="btn btn-sm btn-primary" onClick={connect}>
              Connect
            </button>
          ) : (
            <button className="btn btn-sm btn-ghost" onClick={disconnect}>
              Disconnect
            </button>
          )}
          <button
            className="btn btn-sm btn-ghost text-error"
            onClick={clearMessages}
            title="Clear chat"
          >
            <HiTrash className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {pendingApproval && (
          <div className="alert alert-warning max-w-3xl mx-auto">
            <div className="flex-1">
              <div className="font-semibold">Azure approval required</div>
              <div className="text-sm">{pendingApproval.summary}</div>
            </div>
            <button
              className="btn btn-sm btn-ghost"
              disabled={pendingApproval.submitting}
              onClick={() => decideApproval(false)}
            >
              Reject
            </button>
            <button
              className="btn btn-sm btn-error"
              disabled={pendingApproval.submitting}
              onClick={() => decideApproval(true)}
            >
              {pendingApproval.submitting ? 'Submitting…' : 'Approve'}
            </button>
          </div>
        )}
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-base-content/40">
            <span className="text-5xl mb-4">🎙️</span>
            <p className="text-lg font-medium">Welcome to MoodyBlues</p>
            <p className="text-sm mt-1">
              Type a command or click the mic to start talking
            </p>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`animate-fade-in-up flex ${
              msg.role === 'user' ? 'justify-end' : 'justify-start'
            }`}
          >
            <div
              className={`max-w-[75%] rounded-2xl px-4 py-2.5 text-sm ${
                msg.role === 'user'
                  ? 'bg-primary text-primary-content rounded-br-md'
                  : msg.role === 'error'
                    ? 'bg-error/10 text-error border border-error/20 rounded-bl-md'
                    : 'bg-base-200 text-base-content rounded-bl-md'
              }`}
            >
              <div className="whitespace-pre-wrap">{msg.content}</div>
              <div
                className={`text-[10px] mt-1 ${
                  msg.role === 'user'
                    ? 'text-primary-content/50'
                    : 'text-base-content/30'
                }`}
              >
                {msg.timestamp.toLocaleTimeString()}
              </div>
            </div>
          </div>
        ))}
        <div ref={messagesEndRef} />
      </div>

      {/* Input area */}
      <div className="border-t border-base-300 bg-base-200/50 p-4">
        <form onSubmit={handleSend} className="flex items-center gap-3">
          {/* Mic button */}
          <button
            type="button"
            onClick={toggleMic}
            disabled={!isConnected}
            className={`btn btn-circle btn-lg ${
              micActive
                ? isSpeechActive
                  ? 'btn-error animate-pulse-ring'
                  : 'btn-warning'
                : 'btn-ghost'
            }`}
            title={micActive ? 'Stop mic' : 'Start mic'}
          >
            {micActive ? (
              <HiStop className="w-6 h-6" />
            ) : (
              <HiMicrophone className="w-6 h-6" />
            )}
          </button>

          {/* Text input */}
          <input
            type="text"
            className="input input-bordered flex-1"
            placeholder={
              isConnected ? 'Type a command…' : 'Connect to start…'
            }
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={!isConnected || status === 'processing'}
          />

          {/* Send button */}
          <button
            type="submit"
            className="btn btn-primary btn-circle"
            disabled={!isConnected || !input.trim() || status === 'processing'}
          >
            <HiPaperAirplane className="w-5 h-5" />
          </button>
        </form>

        {/* Voice status indicator */}
        {micActive && (
          <div className="mt-2 text-center">
            <span className="text-xs text-base-content/50">
              {isSpeechActive
                ? '🔴 Listening — speak now…'
                : '🎤 Mic active — waiting for speech…'}
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
