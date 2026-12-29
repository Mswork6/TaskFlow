import { createContext, useContext, useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { accountKey } from './session'
import { boardListKey } from './boards'
import { boardDetailsKey, boardPlacementsKey, forgetBoardData, inboxKey, tasksKey } from './taskData'
import type { BoardSummary } from '../types/api'

// The server only pushes neutral refresh signals (ARCHITECTURE.md §6); the REST
// response stays the source of truth. Close bursts of events into one refresh.
const coalesceDelay = 180

export type RealtimeStatus = 'connecting' | 'connected' | 'reconnecting'
export const RealtimeContext = createContext<RealtimeStatus>('connecting')

export function useRealtimeStatus() {
  return useContext(RealtimeContext)
}

type ServerEvent = { type: 'board.changed'; board_id: string } | { type: 'boards.changed' } | { type: 'inbox.changed' }

export function useRealtime(userId: string) {
  const client = useQueryClient()
  const [status, setStatus] = useState<RealtimeStatus>('connecting')
  useEffect(() => {
    let socket: WebSocket | null = null
    let disposed = false
    let attempts = 0
    let reconnectTimer = 0
    const pending = new Map<string, number>()
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`

    function refreshBoards(boardId: string) {
      void client.invalidateQueries({ queryKey: [...boardDetailsKey(userId), boardId] })
      void client.invalidateQueries({ queryKey: [...boardPlacementsKey(userId), boardId] })
      void client.invalidateQueries({ queryKey: tasksKey(userId) })
    }

    async function refreshBoardLists() {
      // A neutral boards.changed can mean lost access. Re-read the list and
      // evict the cache of every board that disappeared from it.
      const before = client.getQueryData<BoardSummary[]>(boardListKey(userId))
      await client.refetchQueries({ queryKey: boardListKey(userId), type: 'active' })
      const after = client.getQueryData<BoardSummary[]>(boardListKey(userId))
      if (before && after) {
        const visible = new Set(after.map(({ id }) => id))
        for (const board of before) if (!visible.has(board.id)) forgetBoardData(client, userId, board.id)
      }
      void client.invalidateQueries({ queryKey: boardDetailsKey(userId) })
      void client.invalidateQueries({ queryKey: [...accountKey, userId, 'members'] })
      void client.invalidateQueries({ queryKey: inboxKey(userId) })
    }

    function refreshInbox() {
      void client.invalidateQueries({ queryKey: inboxKey(userId) })
      void client.invalidateQueries({ queryKey: tasksKey(userId) })
    }

    function refreshEverything() {
      void client.invalidateQueries({ queryKey: [...accountKey, userId] })
    }

    const refreshes: Record<string, () => void> = {
      boards: refreshBoardLists,
      inbox: refreshInbox,
    }

    // Trailing debounce: repeated events for one scope refresh once, at the end.
    function schedule(scope: string, refresh: () => void) {
      if (disposed) return
      window.clearTimeout(pending.get(scope))
      pending.set(scope, window.setTimeout(() => {
        pending.delete(scope)
        if (!disposed) refresh()
      }, coalesceDelay))
    }

    function handle(event: ServerEvent) {
      if (event.type === 'board.changed') schedule(`board:${event.board_id}`, () => refreshBoards(event.board_id))
      else if (event.type === 'boards.changed') schedule('boards', refreshes.boards)
      else if (event.type === 'inbox.changed') schedule('inbox', refreshes.inbox)
    }

    function connect() {
      if (disposed) return
      socket = new WebSocket(url)
      socket.onopen = () => {
        const reconnected = attempts > 0
        attempts = 0
        setStatus('connected')
        // Data may have been missed while offline; REST is re-read on open.
        if (reconnected) refreshEverything()
      }
      socket.onmessage = (message) => {
        if (typeof message.data !== 'string') return
        try {
          handle(JSON.parse(message.data) as ServerEvent)
        } catch {
          // Unknown payload: ignore, REST stays authoritative.
        }
      }
      socket.onclose = (event) => {
        socket = null
        if (disposed) return
        setStatus('reconnecting')
        // 1008 means the handshake was rejected (expired session or wrong origin);
        // retry rarely until the session query confirms the actual state.
        const delay = event.code === 1008
          ? 30_000
          : Math.min(15_000, 1000 * 2 ** attempts) + Math.random() * 500
        attempts += 1
        reconnectTimer = window.setTimeout(connect, delay)
        if (event.code === 1008) void client.invalidateQueries({ queryKey: ['session'] })
      }
    }

    connect()
    return () => {
      disposed = true
      window.clearTimeout(reconnectTimer)
      for (const timer of pending.values()) window.clearTimeout(timer)
      pending.clear()
      socket?.close()
    }
  }, [client, userId])
  return status
}
