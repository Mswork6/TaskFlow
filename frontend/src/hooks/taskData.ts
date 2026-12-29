import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../api/client'
import { getTask } from '../api/tasks'
import type { BoardDetail, Placement, TaskDetail } from '../types/api'
import { projectPlacement } from '../types/placementOrder'
import { useProtectedRequest } from './protectedRequest'
import { accountKey, useSession } from './session'

export const boardDetailsKey = (userId: string) => [...accountKey, userId, 'board'] as const
const tasksKey = (userId: string) => [...accountKey, userId, 'task'] as const
const taskKey = (userId: string, id: string) => [...tasksKey(userId), id] as const

export function useTask(userId: string, id: string) {
  const authorized = useProtectedRequest()
  return useQuery({
    queryKey: taskKey(userId, id),
    queryFn: async ({ signal }) => {
      try {
        return await authorized(() => getTask(id, signal), signal)
      } catch (error) {
        if (!signal.aborted && error instanceof ApiError && (error.status === 404 || error.status === 403)) return null
        throw error
      }
    },
  })
}

export function useTaskData(userId: string) {
  const client = useQueryClient()
  const { isCurrent } = useSession()
  return {
    applyPlacement(placement: Placement) {
      if (!isCurrent()) return
      const key = [...boardDetailsKey(userId), placement.board_id]
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<BoardDetail | null>(key, (board) =>
        board ? { ...board, columns: projectPlacement(board.columns, placement) } : board)
    },
    forgetBoard(id: string) {
      if (!isCurrent()) return
      client.removeQueries({
        queryKey: tasksKey(userId),
        predicate: (query) => (query.state.data as TaskDetail | null | undefined)?.placements.some(({ board_id }) => board_id === id) ?? false,
      })
    },
    async refresh(boardId?: string) {
      if (!isCurrent()) return
      await Promise.all([
        client.invalidateQueries({ queryKey: boardId ? [...boardDetailsKey(userId), boardId] : boardDetailsKey(userId) }),
        client.invalidateQueries({ queryKey: tasksKey(userId) }),
      ])
    },
    update(id: string, task: TaskDetail | null) {
      if (!isCurrent()) return
      const key = taskKey(userId, id)
      void client.cancelQueries({ queryKey: key })
      client.setQueryData(key, task)
    },
  }
}
