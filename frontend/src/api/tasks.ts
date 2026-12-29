import type { Placement, TaskChanges, TaskDetail, TaskSearchResult } from '../types/api'
import { boardError } from './boards'
import { ApiError, request } from './client'

export const getTask = (id: string, signal: AbortSignal) =>
  request<TaskDetail>(`/tasks/${id}`, { signal })
export const listInbox = (signal: AbortSignal) => request<TaskDetail[]>('/inbox', { signal })
export const listBoardTasks = (boardId: string, offset: number, signal: AbortSignal) =>
  request<TaskSearchResult>(`/tasks?board_id=${boardId}&limit=100&offset=${offset}`, { signal })
export const createTask = (title: string, boardId?: string, columnId?: string) =>
  request<TaskDetail>('/tasks', { method: 'POST', body: { title, board_id: boardId, column_id: columnId } })
export const addPlacement = (id: string, boardId: string, columnId: string, position?: number) =>
  request<Placement>(`/tasks/${id}/placements`, { method: 'POST', body: { board_id: boardId, column_id: columnId, position } })
export const updateTask = (id: string, body: TaskChanges) =>
  request<TaskDetail>(`/tasks/${id}`, { method: 'PATCH', body })
export const movePlacement = (id: string, columnId: string, position: number) =>
  request<Placement>(`/placements/${id}`, { method: 'PATCH', body: { column_id: columnId, position } })
export const deletePlacement = (id: string) =>
  request<void>(`/placements/${id}?confirm=true`, { method: 'DELETE' })
export const deleteTask = (id: string) =>
  request<void>(`/tasks/${id}?confirm=true`, { method: 'DELETE' })

export function taskError(error: unknown, action: string) {
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'task_not_found': return 'Задача больше недоступна.'
      case 'placement_not_found': return 'Карточка больше недоступна.'
      case 'placement_author_required': return 'Добавить задачу на доску может только её автор.'
      case 'placement_already_exists': return 'Задача уже размещена на этой доске.'
      case 'task_delete_forbidden': return 'Не удалось удалить задачу целиком. Действие недоступно.'
      case 'placement_position_out_of_range': return 'Порядок карточек изменился. Повторите перемещение.'
      case 'invalid_assignee': return 'Исполнитель больше не входит в состав доски. Выберите другого исполнителя.'
      case 'invalid_assignee_context':
      case 'task_context_changed': return 'Условия работы с задачей изменились. Проверьте данные и попробуйте снова.'
    }
  }
  return boardError(error, action)
}
