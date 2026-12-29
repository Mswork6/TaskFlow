import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../api/client'
import { getTask, listBoardTasks, listInbox } from '../api/tasks'
import type { BoardCard, BoardDetail, Placement, TaskDetail } from '../types/api'
import { projectPlacement } from '../types/placementOrder'
import { useProtectedRequest } from './protectedRequest'
import { accountKey, useSession } from './session'

export const boardDetailsKey = (userId: string) => [...accountKey, userId, 'board'] as const
export const tasksKey = (userId: string) => [...accountKey, userId, 'task'] as const
const taskKey = (userId: string, id: string) => [...tasksKey(userId), id] as const
export const inboxKey = (userId: string) => [...accountKey, userId, 'inbox'] as const
export const boardPlacementsKey = (userId: string) => [...accountKey, userId, 'board-placements'] as const

export function useInbox(userId: string) {
  const authorized = useProtectedRequest()
  return useQuery({ queryKey: inboxKey(userId), queryFn: ({ signal }) => authorized(() => listInbox(signal), signal) })
}

export function useBoardPlacements(userId: string, boardId: string, enabled: boolean) {
  const authorized = useProtectedRequest()
  return useQuery({
    queryKey: [...boardPlacementsKey(userId), boardId],
    enabled,
    queryFn: async ({ signal }) => {
      const placements: Record<string, string[]> = {}
      try {
        for (let offset = 0; ; offset += 100) {
          const page = await authorized(() => listBoardTasks(boardId, offset, signal), signal)
          for (const task of page.items) placements[task.id] = task.placements.map(({ board_id }) => board_id)
          if (!page.has_more) return placements
        }
      } catch (error) {
        if (!signal.aborted && error instanceof ApiError && (error.status === 404 || error.status === 403)) return {}
        throw error
      }
    },
  })
}

// Drops every cached trace of a board the user can no longer access. Tasks
// stay cached while at least one accessible placement remains (the server
// returns only accessible placements, so the cache reflects actual rights).
export function forgetBoardData(client: ReturnType<typeof useQueryClient>, userId: string, boardId: string) {
  void client.cancelQueries({ queryKey: boardPlacementsKey(userId) })
  client.setQueriesData<Record<string, string[]>>({ queryKey: boardPlacementsKey(userId) }, (data) => data &&
    Object.fromEntries(Object.entries(data).map(([taskId, boards]) => [taskId, boards.filter((board) => board !== boardId)])))
  void client.invalidateQueries({ queryKey: boardPlacementsKey(userId) })
  // Tasks whose cached placements were all on the lost board are gone for this user.
  client.removeQueries({
    queryKey: tasksKey(userId),
    predicate: (query) => {
      const task = query.state.data as TaskDetail | null | undefined
      if (!task) return false
      return task.placements.length > 0 && task.placements.every((placement) => placement.board_id === boardId)
    },
  })
  client.setQueriesData<TaskDetail | null>({ queryKey: tasksKey(userId) }, (task) =>
    task?.placements.some(({ board_id }) => board_id === boardId)
      ? { ...task, placements: task.placements.filter(({ board_id }) => board_id !== boardId) }
      : task)
  client.removeQueries({ queryKey: [...accountKey, userId, 'members', boardId] })
}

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
    applyPlacement(placement: Placement, card?: BoardCard) {
      if (!isCurrent()) return
      const key = [...boardDetailsKey(userId), placement.board_id]
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<BoardDetail | null>(key, (board) =>
        board ? { ...board, columns: projectPlacement(board.columns, placement, card) } : board)
    },
    forgetBoard(id: string) {
      if (!isCurrent()) return
      forgetBoardData(client, userId, id)
    },
    async refresh(boardId?: string) {
      if (!isCurrent()) return
      await Promise.all([
        client.invalidateQueries({ queryKey: boardId ? [...boardDetailsKey(userId), boardId] : boardDetailsKey(userId) }),
        client.invalidateQueries({ queryKey: tasksKey(userId) }),
        client.invalidateQueries({ queryKey: boardPlacementsKey(userId) }),
        client.invalidateQueries({ queryKey: inboxKey(userId) }),
      ])
    },
    update(id: string, task: TaskDetail | null) {
      if (!isCurrent()) return
      const key = taskKey(userId, id)
      void client.cancelQueries({ queryKey: key })
      client.setQueryData<TaskDetail | null>(key, (old) => task && { ...task, is_author: task.is_author ?? old?.is_author })
    },
    updateInbox(task: TaskDetail, remove = false) {
      if (!isCurrent()) return
      void client.cancelQueries({ queryKey: inboxKey(userId) })
      client.setQueryData<TaskDetail[]>(inboxKey(userId), (old) => {
        const remaining = old?.filter(({ id }) => id !== task.id) ?? []
        return remove ? remaining : [task, ...remaining]
      })
    },
  }
}
