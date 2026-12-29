import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getBoard, listBoards, listMembers } from '../api/boards'
import { ApiError } from '../api/client'
import type { BoardDetail, BoardSummary, Column } from '../types/api'
import { projectColumn } from '../types/columnOrder'
import { useProtectedRequest } from './protectedRequest'
import { accountKey, useSession } from './session'
import { boardDetailsKey, useTaskData } from './taskData'

export const boardListKey = (userId: string) => [...accountKey, userId, 'boards'] as const
const listKey = boardListKey
const boardKey = (userId: string, id: string) => [...boardDetailsKey(userId), id] as const
export const membersKey = (userId: string, id: string) => [...accountKey, userId, 'members', id] as const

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

export function useBoard(userId: string, id: string, enabled = true) {
  const authorized = useProtectedRequest()
  const client = useQueryClient()
  const list = useBoardListCache(userId)
  const tasks = useTaskData(userId)
  return useQuery({
    queryKey: boardKey(userId, id),
    enabled,
    queryFn: async ({ signal }) => {
      try {
        return await authorized(() => getBoard(id, signal), signal)
      } catch (error) {
        if (signal.aborted || !unavailable(error)) throw error
        client.removeQueries({ queryKey: membersKey(userId, id) })
        tasks.forgetBoard(id)
        list.remove(id)
        return null
      }
    },
  })
}

function useRemoveBoardCache(userId: string, id?: string) {
  const client = useQueryClient()
  const list = useBoardListCache(userId)
  const tasks = useTaskData(userId)
  return () => {
    if (!id) return
    void client.cancelQueries({ queryKey: boardKey(userId, id) })
    client.setQueryData(boardKey(userId, id), null)
    tasks.forgetBoard(id)
    list.remove(id)
  }
}

export function useMembers(userId: string, id: string, enabled = true) {
  const authorized = useProtectedRequest()
  const client = useQueryClient()
  const remove = useRemoveBoardCache(userId, id)
  return useQuery({
    queryKey: membersKey(userId, id),
    enabled,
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
  const tasks = useTaskData(userId)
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
      } else if ((unavailable(error) && !['user_not_found', 'task_delete_forbidden'].includes(error.code)) ||
        ['column_position_out_of_range', 'placement_position_out_of_range', 'task_context_changed'].includes(error.code)) {
        await refresh()
      }
    },
  })
  return {
    pending: mutation.isPending,
    applyColumn(column: Column) {
      if (!id || column.board_id !== id || !isCurrent()) return
      const key = boardKey(userId, id)
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<BoardDetail | null>(key, (board) => board && {
        ...board,
        columns: projectColumn(board.columns, column.id, column.position),
      })
    },
    async run<T>(operation: () => Promise<T>): Promise<T> {
      return await mutation.mutateAsync(operation) as T
    },
    refresh,
    refreshRelated: tasks.refresh,
    remove: removeBoard,
  }
}
