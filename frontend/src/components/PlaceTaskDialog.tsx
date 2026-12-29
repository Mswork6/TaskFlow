import { useId, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { addPlacement, taskError } from '../api/tasks'
import { useBoard, useBoards } from '../hooks/boards'
import { useProtectedRequest } from '../hooks/protectedRequest'
import type { TaskDetail } from '../types/api'
import { Dialog, DialogCancel } from './Dialogs'
import { TaskSelect } from './TaskFields'
import { TransitionNotice } from './TransitionNotice'

export function PlaceTaskDialog({ task, userId, onClose, onPlaced, onConflict }: {
  task: TaskDetail; userId: string; onClose: () => void; onPlaced: () => void; onConflict: () => void
}) {
  const [boardId, setBoardId] = useState('')
  const [columnId, setColumnId] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [placed, setPlaced] = useState(false)
  const [leaveForBoard, setLeaveForBoard] = useState(false)
  const [openBoard, setOpenBoard] = useState('')
  const navigate = useNavigate()
  const id = useId()
  const request = useProtectedRequest()
  const boards = useBoards(userId)
  const occupied = new Set(task.placements.map(({ board_id }) => board_id))
  const available = boards.data?.filter(({ id }) => !occupied.has(id)) ?? []
  const selectedBoard = available.find(({ id }) => id === boardId)
  const board = useBoard(userId, boardId, Boolean(selectedBoard))
  const columns = board.data?.columns ?? []
  const selectedColumn = selectedBoard && columns.find(({ id }) => id === columnId)
  const action = task.is_inbox ? 'распределить задачу' : 'добавить задачу на доску'

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!selectedColumn || pending || placed) return
    setPending(true)
    setError('')
    try {
      await request(() => addPlacement(task.id, boardId, columnId))
      setPlaced(true)
    } catch (failure) {
      setError(taskError(failure, action))
      if (failure instanceof ApiError) {
        if (failure.status === 404 || failure.status === 409) {
          void boards.refetch()
          void board.refetch()
          onConflict()
        }
      }
    } finally {
      setPending(false)
    }
  }

  return (
    <Dialog title={task.is_inbox ? 'Распределить на доску' : 'Добавить на доску'} onClose={onClose}
      busy={pending} closing={placed || Boolean(openBoard)}
      onClosed={placed ? onPlaced : openBoard ? () => navigate(`/boards/${openBoard}`) : undefined}>
      <form className="form-stack" data-dirty={Boolean(selectedBoard && !placed)} onSubmit={submit}>
        <p>«{task.title}»</p>
        {boards.isPending && <p role="status">Загружаем доски…</p>}
        {boards.isError && <div className="error-notice" role="alert">
          <p>{taskError(boards.error, 'загрузить доски')}</p>
          <button type="button" className="text-button" onClick={() => { void boards.refetch() }}>Повторить загрузку</button>
        </div>}
        {boards.isSuccess && !available.length && <p>{boards.data.length
          ? 'Нет доступных досок для добавления.' : 'Сначала создайте доску.'}</p>}
        {available.length > 0 && <>
          <div className="field">
            <label id={`${id}-board-label`} htmlFor={`${id}-board`}>Доска</label>
            <TaskSelect id={`${id}-board`} value={selectedBoard?.id ?? ''} disabled={pending}
              options={available.map(({ id, name }) => ({ value: id, label: name }))} onChange={(next) => {
                if (next === boardId) return
                setBoardId(next)
                setColumnId('')
                setError('')
                setLeaveForBoard(false)
              }} />
          </div>
          <div className="field">
            <label id={`${id}-column-label`} htmlFor={`${id}-column`}>Колонка</label>
            <TaskSelect id={`${id}-column`} disabled={pending || !selectedBoard || !columns.length}
              value={selectedColumn ? columnId : ''} options={columns.map(({ id, name }) => ({ value: id, label: name }))}
              onChange={(next) => { setColumnId(next); setError('') }} />
          </div>
        </>}
        {selectedBoard && board.isPending && <p role="status">Загружаем колонки…</p>}
        {selectedBoard && board.isError && <div className="error-notice" role="alert">
          <p>{taskError(board.error, 'загрузить колонки')}</p>
          <button type="button" className="text-button" onClick={() => { void board.refetch() }}>Повторить загрузку</button>
        </div>}
        {selectedBoard && board.data && !columns.length && <div className="form-stack">
          <p>Сначала создайте колонку на этой доске.</p>
          {task.is_inbox && (leaveForBoard ? <button type="button" className="text-button justify-self-start"
            onClick={() => setOpenBoard(selectedBoard.id)}>Закрыть диалог и открыть доску</button>
            : <button type="button" className="text-button justify-self-start" onClick={() => setLeaveForBoard(true)}>Открыть доску</button>)}
        </div>}
        <TransitionNotice className="placement-notice" error message={error} />
        <div className="dialog-actions">
          <DialogCancel disabled={pending} />
          <button className="button button-primary" disabled={pending || !selectedColumn}>
            {pending ? 'Сохраняем…' : task.is_inbox ? 'Распределить' : 'Добавить'}
          </button>
        </div>
      </form>
    </Dialog>
  )
}
