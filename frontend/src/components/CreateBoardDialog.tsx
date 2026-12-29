import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { boardError, createBoard } from '../api/boards'
import { ApiError } from '../api/client'
import { useBoardListCache, useBoardOperation, type useBoards } from '../hooks/boards'
import type { BoardSummary } from '../types/api'
import { Dialog, NameForm } from './Dialogs'

function unconfirmed(error: unknown) {
  return error instanceof TypeError || error instanceof SyntaxError ||
    (error instanceof ApiError && error.status >= 500)
}

export function CreateBoardDialog({ userId, boards, onClose }: {
  userId: string; boards: ReturnType<typeof useBoards>; onClose: () => void
}) {
  const [type, setType] = useState<BoardSummary['type']>('personal')
  const [attempt, setAttempt] = useState<{ name: string; type: BoardSummary['type'] } | null>(null)
  const operation = useBoardOperation(userId)
  const list = useBoardListCache(userId)
  const navigate = useNavigate()
  return (
    <Dialog title="Создать доску" onClose={onClose} busy={operation.pending}>
      <NameForm action="создать доску" submitLabel="Создать" onClose={onClose}
        describeError={(error) => unconfirmed(error) ? '' : boardError(error, 'создать доску')}
        onSave={async (name) => {
          setAttempt(null)
          try {
            const board = await operation.run(() => createBoard(name, type))
            list.update(board)
            onClose()
            navigate(`/boards/${board.id}`)
          } catch (error) {
            if (unconfirmed(error)) {
              setAttempt({ name, type })
              void list.refresh()
            }
            throw error
          }
        }}>
        <fieldset className="board-types" disabled={operation.pending}>
          <legend>Тип доски</legend>
          <label><input type="radio" checked={type === 'personal'} name="board-type"
            onChange={() => setType('personal')} /><span>Личная<small>Доступна только вам.</small></span></label>
          <label><input type="radio" checked={type === 'shared'} name="board-type"
            onChange={() => setType('shared')} /><span>Общая<small>Вы сможете приглашать участников.</small></span></label>
        </fieldset>
        {attempt && (
          <div className="error-notice">
            <p role="alert">Не удалось подтвердить создание доски. Проверьте список досок перед повторной отправкой.</p>
            <p className="mt-2" role="status">{boards.isFetching ? 'Обновляем список досок…'
              : boards.isError || !boards.data ? 'Не удалось обновить список досок.'
              : boards.data.some((board) => board.name === attempt.name && board.type === attempt.type)
                ? `В списке есть доска «${attempt.name}» с выбранным типом.`
                : `В списке пока нет доски «${attempt.name}» с выбранным типом.`}</p>
            <button type="button" className="text-button" disabled={boards.isFetching}
              onClick={() => { void list.refresh() }}>Обновить список досок</button>
          </div>
        )}
      </NameForm>
    </Dialog>
  )
}
