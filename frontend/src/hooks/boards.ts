import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getBoard, listBoards, listMembers } from '../api/boards'
import { ApiError } from '../api/client'
import type { BoardSummary } from '../types/api'
import { useProtectedRequest } from './protectedRequest'
import { accountKey, useSession } from './session'

const listKey = (userId: string) => [...accountKey, userId, 'boards'] as const
const boardKey = (userId: string, id: string) => [...accountKey, userId, 'board', id] as const
const membersKey = (userId: string, id: string) => [...accountKey, userId, 'members', id] as const

export function useBoards(userId: string) {
  const authorized = useProtectedRequest()
  return useQuery({
    queryKey: listKey(userId),
    queryFn: ({ signal }) => authorized(() => listBoards(signal), signal),
  })
}

export function useBoardListCache(userId: string) {
  const client = useQueryClient()
  const key = listKey(userId)
  const refresh = () => client.invalidateQueries({ queryKey: key })
  return {
    update(board: BoardSummary) {
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<BoardSummary[]>(key, (old) => {
        if (!old) return undefined
        return old.some((item) => item.id === board.id)
          ? old.map((item) => item.id === board.id ? board : item)
          : [...old, board]
      })
      void refresh()
    },
    remove(id: string) {
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<BoardSummary[]>(key, (old) => old?.filter((item) => item.id !== id))
      void refresh()
    },
    refresh() {
      void client.cancelQueries({ queryKey: key })
      return refresh()
    },
  }
}

function unavailable(error: unknown) {
  return error instanceof ApiError && (error.status === 404 || error.status === 403)
}

export function useBoard(userId: string, id: string) {
  const authorized = useProtectedRequest()
  const client = useQueryClient()
  const list = useBoardListCache(userId)
  return useQuery({
    queryKey: boardKey(userId, id),
    queryFn: async ({ signal }) => {
      try {
        return await authorized(() => getBoard(id, signal), signal)
      } catch (error) {
        if (signal.aborted || !unavailable(error)) throw error
        client.removeQueries({ queryKey: membersKey(userId, id) })
        list.remove(id)
        return null
      }
    },
  })
}

function useRemoveBoardCache(userId: string, id?: string) {
  const client = useQueryClient()
  const list = useBoardListCache(userId)
  return () => {
    if (!id) return
    void client.cancelQueries({ queryKey: boardKey(userId, id) })
    client.setQueryData(boardKey(userId, id), null)
    list.remove(id)
  }
}

export function useMembers(userId: string, id: string) {
  const authorized = useProtectedRequest()
  const client = useQueryClient()
  const remove = useRemoveBoardCache(userId, id)
  return useQuery({
    queryKey: membersKey(userId, id),
    queryFn: async ({ signal }) => {
      try {
        return await authorized(() => listMembers(id, signal), signal)
      } catch (error) {
        if (signal.aborted || !unavailable(error)) throw error
        client.setQueryData(membersKey(userId, id), null)
        remove()
        return null
      }
    },
  })
}

export function useBoardOperation(userId: string, id?: string) {
  const authorized = useProtectedRequest()
  const { isCurrent } = useSession()
  const client = useQueryClient()
  const remove = useRemoveBoardCache(userId, id)
  const refresh = async () => {
    if (!id || !isCurrent()) return
    await Promise.all([
      client.invalidateQueries({ queryKey: boardKey(userId, id) }),
      client.invalidateQueries({ queryKey: membersKey(userId, id) }),
    ])
  }
  function removeBoard() {
    if (!id || !isCurrent()) return
    client.removeQueries({ queryKey: membersKey(userId, id) })
    remove()
  }
  const mutation = useMutation({
    retry: false,
    mutationFn: (operation: () => Promise<unknown>) => authorized(operation),
    onError: async (error) => {
      if (!id || !isCurrent()) return
      if (error instanceof TypeError) await refresh()
      if (!(error instanceof ApiError)) return
      if (error.code === 'board_not_found') {
        removeBoard()
      } else if ((unavailable(error) && error.code !== 'user_not_found') || error.code === 'column_position_out_of_range') {
        await refresh()
      }
    },
  })
  return {
    pending: mutation.isPending,
    async run<T>(operation: () => Promise<T>): Promise<T> {
      return await mutation.mutateAsync(operation) as T
    },
    refresh,
    remove: removeBoard,
  }
}
