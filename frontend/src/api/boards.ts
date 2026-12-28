import type { BoardDetail, BoardMembers, BoardSummary, Column, User } from '../types/api'
import { ApiError, errorMessage, request } from './client'

export const listBoards = (signal: AbortSignal) => request<BoardSummary[]>('/boards', { signal })
export const getBoard = (id: string, signal: AbortSignal) => request<BoardDetail>(`/boards/${id}`, { signal })
export const createBoard = (name: string, type: BoardSummary['type']) =>
  request<BoardSummary>('/boards', { method: 'POST', body: { name, type } })
export const renameBoard = (id: string, name: string) =>
  request<BoardSummary>(`/boards/${id}`, { method: 'PATCH', body: { name } })
export const deleteBoard = (id: string) =>
  request<void>(`/boards/${id}?confirm=true`, { method: 'DELETE' })
export const listMembers = (id: string, signal: AbortSignal) =>
  request<BoardMembers>(`/boards/${id}/members`, { signal })
export const inviteMember = (id: string, email: string, confirmMakeShared: boolean) =>
  request<User>(`/boards/${id}/members`, {
    method: 'POST', body: { email, confirm_make_shared: confirmMakeShared },
  })
export const removeMember = (id: string, userId: string) =>
  request<void>(`/boards/${id}/members/${userId}`, { method: 'DELETE' })
export const createColumn = (boardId: string, name: string) =>
  request<Column>(`/boards/${boardId}/columns`, { method: 'POST', body: { name } })
export const updateColumn = (id: string, body: { name?: string; position?: number }) =>
  request<Column>(`/columns/${id}`, { method: 'PATCH', body })
export const deleteColumn = (id: string) =>
  request<void>(`/columns/${id}?confirm=true`, { method: 'DELETE' })

export function boardError(error: unknown, action: string): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'user_not_found': return 'Пользователь с таким email не зарегистрирован.'
      case 'member_already_exists':
      case 'owner_cannot_be_member': return 'У пользователя уже есть доступ к доске.'
      case 'member_not_found': return 'Пользователь больше не состоит в этой доске.'
      case 'board_owner_required': return 'Это действие доступно только владельцу доски.'
      case 'board_not_found': return 'Доска больше недоступна.'
      case 'column_not_found': return 'Колонка больше недоступна. Обновите доску.'
      case 'column_position_out_of_range': return 'Порядок колонок изменился. Попробуйте переместить колонку снова.'
      case 'validation_error': return `Не удалось ${action}. Проверьте введённые данные.`
      case 'csrf_failed': return errorMessage(error)
    }
  }
  if (error instanceof TypeError) return `Не удалось ${action}. Проверьте подключение и попробуйте снова.`
  return `Не удалось ${action}. Попробуйте снова.`
}
