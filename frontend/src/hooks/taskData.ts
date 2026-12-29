import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../api/client'
import { getTask } from '../api/tasks'
import type { BoardDetail, Placement, TaskDetail } from '../types/api'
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
      client.setQueryData<BoardDetail | null>(key, (board) => {
        const source = board?.columns.find((column) => column.cards.some(({ id }) => id === placement.id))
        const card = source?.cards.find(({ id }) => id === placement.id)
        const destination = board?.columns.find(({ id }) => id === placement.column_id)
        if (!board || !source || !card || !destination) return board
        const targetCards = destination.cards.filter(({ id }) => id !== placement.id)
        if (placement.position > targetCards.length) return board
        targetCards.splice(placement.position, 0, { ...card, ...placement })
        return {
          ...board,
          columns: board.columns.map((column) => {
            if (column.id !== source.id && column.id !== destination.id) return column
            const cards = column.id === destination.id ? targetCards : column.cards.filter(({ id }) => id !== placement.id)
            return { ...column, cards: cards.map((item, position) => ({ ...item, position })) }
          }),
        }
      })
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
