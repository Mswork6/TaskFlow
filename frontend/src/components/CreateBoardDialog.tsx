import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createBoard } from '../api/boards'
import { useBoardListCache, useBoardOperation } from '../hooks/boards'
import type { BoardSummary } from '../types/api'
import { Dialog, NameForm } from './Dialogs'

export function CreateBoardDialog({ userId, onClose }: { userId: string; onClose: () => void }) {
  const [type, setType] = useState<BoardSummary['type']>('personal')
  const operation = useBoardOperation(userId)
  const list = useBoardListCache(userId)
  const navigate = useNavigate()
  return (
    <Dialog title="Создать доску" onClose={onClose} busy={operation.pending}>
      <NameForm action="создать доску" submitLabel="Создать" onClose={onClose} onSave={async (name) => {
        const board = await operation.run(() => createBoard(name, type))
        list.update(board)
        onClose()
        navigate(`/boards/${board.id}`)
      }}>
        <fieldset className="board-types" disabled={operation.pending}>
          <legend>Тип доски</legend>
          <label><input type="radio" checked={type === 'personal'} name="board-type"
            onChange={() => setType('personal')} /><span>Личная<small>Доступна только вам.</small></span></label>
          <label><input type="radio" checked={type === 'shared'} name="board-type"
            onChange={() => setType('shared')} /><span>Общая<small>Вы сможете приглашать участников.</small></span></label>
        </fieldset>
      </NameForm>
    </Dialog>
  )
}
