import { useState, useEffect, useCallback } from 'react'
import { getConversations } from '../api'
import {
  HiOutlineMagnifyingGlass,
  HiOutlineArrowPath,
  HiOutlineChatBubbleLeftEllipsis,
  HiChevronDown,
  HiChevronUp,
} from 'react-icons/hi2'

export default function LogsPage() {
  const [logs, setLogs] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [expandedId, setExpandedId] = useState(null)
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(false)
  const pageSize = 50

  const loadLogs = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await getConversations({
        page,
        page_size: pageSize,
        search: search || undefined,
      })
      setLogs(res.data.conversations || [])
      setHasMore(res.data.has_more || false)
    } catch (e) {
      setError(e.response?.data?.error || e.message)
    } finally {
      setLoading(false)
    }
  }, [page, search])

  useEffect(() => {
    // External API state is intentionally synchronized after filter changes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadLogs()
  }, [loadLogs])

  const handleSearch = (e) => {
    e.preventDefault()
    setPage(1)
    setSearch(searchInput.trim())
  }

  const groupedLogs = Array.from(
    logs
      .reduce((turns, entry) => {
        const key = entry.turn_id || entry.id
        if (!turns.has(key)) {
          turns.set(key, {
            id: key,
            userMessage: null,
            assistantMessage: null,
            tools: [],
            systems: [],
            timestamp: entry.created_at,
          })
        }
        const turn = turns.get(key)
        if (entry.role === 'user') turn.userMessage = entry.content
        else if (entry.role === 'assistant') turn.assistantMessage = entry.content
        else if (entry.role === 'tool') {
          turn.tools.push({ name: entry.tool_name, content: entry.content })
        } else if (entry.role === 'system') {
          turn.systems.push(entry.content)
        }
        return turns
      }, new Map())
      .values(),
  )

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-3 border-b border-base-300 bg-base-200/50">
        <h2 className="text-lg font-semibold">Conversation Logs</h2>
        <button className="btn btn-sm btn-ghost" onClick={loadLogs}>
          <HiOutlineArrowPath className="w-4 h-4" />
          Refresh
        </button>
      </div>

      {/* Search */}
      <div className="px-6 py-3 border-b border-base-300">
        <form onSubmit={handleSearch} className="flex gap-2">
          <div className="relative flex-1">
            <HiOutlineMagnifyingGlass className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-base-content/40" />
            <input
              type="text"
              className="input input-bordered input-sm w-full pl-9"
              placeholder="Search conversations…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-sm btn-primary">
            Search
          </button>
        </form>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-6">
        {error && (
          <div className="alert alert-error mb-4">
            <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div className="flex justify-center py-8">
            <span className="loading loading-spinner loading-lg text-primary" />
          </div>
        ) : groupedLogs.length === 0 ? (
          <div className="text-center py-12 text-base-content/40">
            <HiOutlineChatBubbleLeftEllipsis className="w-12 h-12 mx-auto mb-3" />
            <p className="font-medium">No conversations yet</p>
            <p className="text-sm mt-1">
              Start chatting to see conversation history here
            </p>
          </div>
        ) : (
          <div className="space-y-2 max-w-3xl">
            {groupedLogs.map((entry) => (
              <div
                key={entry.id}
                className="rounded-lg bg-base-200 overflow-hidden"
              >
                {/* Summary row */}
                <button
                  className="w-full flex items-start gap-3 p-3 hover:bg-base-300 transition-colors text-left"
                  onClick={() =>
                    setExpandedId(
                      expandedId === entry.id ? null : entry.id,
                    )
                  }
                >
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium truncate">
                      {entry.userMessage ||
                        entry.assistantMessage ||
                        entry.systems[0] ||
                        '(system event)'}
                    </div>
                    {entry.assistantMessage && (
                      <div className="text-xs text-base-content/50 mt-1 truncate">
                        → {entry.assistantMessage}
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    {entry.tools.length > 0 && (
                      <span className="badge badge-ghost badge-xs">
                        {entry.tools.length} tool{entry.tools.length === 1 ? '' : 's'}
                      </span>
                    )}
                    <span className="text-xs text-base-content/40">
                      {new Date(entry.timestamp).toLocaleString()}
                    </span>
                    {expandedId === entry.id ? (
                      <HiChevronUp className="w-4 h-4 text-base-content/40" />
                    ) : (
                      <HiChevronDown className="w-4 h-4 text-base-content/40" />
                    )}
                  </div>
                </button>

                {/* Expanded detail */}
                {expandedId === entry.id && (
                  <div className="border-t border-base-300 p-4 space-y-3 bg-base-100">
                    {entry.userMessage && (
                      <div>
                        <div className="text-xs font-medium text-base-content/50 mb-1">
                          User
                        </div>
                        <div className="text-sm whitespace-pre-wrap">
                          {entry.userMessage}
                        </div>
                      </div>
                    )}
                    {entry.assistantMessage && (
                      <div>
                        <div className="text-xs font-medium text-base-content/50 mb-1">
                          Assistant
                        </div>
                        <div className="text-sm whitespace-pre-wrap">
                          {entry.assistantMessage}
                        </div>
                      </div>
                    )}
                    {entry.tools.map((tool, index) => (
                      <div key={`${tool.name}-${index}`}>
                        <div className="text-xs font-medium text-base-content/50 mb-1">
                          Tool: {tool.name || 'unknown'}
                        </div>
                        <div className="text-sm whitespace-pre-wrap font-mono">
                          {tool.content}
                        </div>
                      </div>
                    ))}
                    {entry.systems.map((message, index) => (
                      <div key={`system-${index}`}>
                        <div className="text-xs font-medium text-base-content/50 mb-1">
                          System
                        </div>
                        <div className="text-sm whitespace-pre-wrap">{message}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}

            {/* Pagination */}
            <div className="flex justify-center gap-2 pt-4">
              <button
                className="btn btn-sm btn-ghost"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </button>
              <span className="btn btn-sm btn-ghost no-animation">
                Page {page}
              </span>
              <button
                className="btn btn-sm btn-ghost"
                disabled={!hasMore}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
