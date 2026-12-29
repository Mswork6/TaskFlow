import { useEffect, useId, useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'
import * as api from '../api/tasks'
import { useBoardOperation, useMembers } from '../hooks/boards'
import { useTask, useTaskData } from '../hooks/taskData'
import type { BoardCard, BoardColumn, BoardDetail, TaskChanges } from '../types/api'
import { Confirmation, ConfirmDialog, Dialog } from './Dialogs'
import { TaskDetails } from './TaskDetails'
import { TaskSelect } from './TaskFields'
import { PlaceTaskDialog } from './PlaceTaskDialog'
import { TaskPlacements } from './TaskPlacements'
import { TransitionNotice } from './TransitionNotice'

export function BoardTaskDetails({ board, card, userId, onClose, showPlacements }: {
  board: BoardDetail; card: BoardCard; userId: string; onClose: () => void; showPlacements?: boolean
}) {
  const query = useTask(userId, card.task_id)
  const shared = board.type === 'shared'
  const members = useMembers(userId, board.id, shared)
  const operation = useBoardOperation(userId, board.id)
  const cache = useTaskData(userId)
  const [addingPlacement, setAddingPlacement] = useState(false)
  const [placed, setPlaced] = useState(false)
  const hasPlacement = query.data?.placements.some(({ id }) => id === card.id)
  const missing = query.isSuccess && query.isFetchedAfterMount && !query.isFetching && !hasPlacement

  useEffect(() => {
    if (!missing) return
    onClose()
    void operation.refresh()
  }, [missing, onClose, operation.refresh])

  if (missing) return null
  const retry = (error: Error, action: string, refetch: () => unknown) => (
    <div className="error-notice" role="alert">
      <p>{api.taskError(error, action)}</p>
      <button type="button" className="text-button" onClick={() => { void refetch() }}>Повторить загрузку</button>
    </div>
  )
  const notice = query.isError ? retry(query.error, 'загрузить задачу', query.refetch) : undefined
  if (!query.data || !hasPlacement) return (
    <Dialog title="Задача" wide onClose={onClose}>
      {notice ?? <p role="status">Загружаем задачу…</p>}
    </Dialog>
  )
  const task = query.data
  const author = task.is_author ?? task.created_by === userId
  async function save(changes: TaskChanges) {
    try {
      const updated = await operation.run(() => api.updateTask(task.id, changes))
      cache.update(task.id, updated)
      await cache.refresh()
    } catch (error) {
      if (error instanceof TypeError || (error instanceof ApiError && error.status >= 500)) void cache.refresh()
      if (error instanceof ApiError && error.status === 404) void query.refetch()
      if (error instanceof ApiError && error.code === 'invalid_assignee') void members.refetch()
      throw error
    }
  }
  return <>
    <TaskDetails task={task} notice={notice} onClose={onClose} onSave={save}
      extra={(leave) => <>
        <TaskPlacements task={task} current={board} userId={userId} leave={leave} focusOnOpen={showPlacements}
          onAdd={author ? () => { setPlaced(false); setAddingPlacement(true) } : undefined} />
        <TransitionNotice className="placement-notice success" message={placed ? 'Задача размещена на доске.' : ''} />
      </>}
      onDelete={author ? async () => {
        try {
          await operation.run(() => api.deleteTask(task.id))
        } catch (error) {
          if (error instanceof ApiError && error.status === 404) void query.refetch()
          throw error
        }
      } : undefined}
      afterDelete={() => {
        onClose()
        cache.update(task.id, null)
        void cache.refresh()
      }}
      assignment={shared ? {
        boardId: board.id,
        ready: members.isSuccess && Boolean(members.data),
        candidates: members.data ? [members.data.owner, ...members.data.members] : [],
        notice: members.isError ? retry(members.error, 'загрузить участников', members.refetch)
          : members.isPending ? <p role="status">Загружаем участников…</p> : undefined,
      } : undefined} />
    {addingPlacement && author && <PlaceTaskDialog task={task} userId={userId} onClose={() => setAddingPlacement(false)}
      onConflict={() => { void query.refetch() }} onPlaced={() => {
        setAddingPlacement(false)
        setPlaced(true)
        void cache.refresh()
      }} />}
  </>
}

function maxPosition(column: BoardColumn | undefined, card: BoardCard) {
  if (!column) return 1
  return column.cards.length + (column.id === card.column_id ? 0 : 1)
}

export function MoveCardDialog({ card, columns, onMove, onClose }: {
  card: BoardCard; columns: BoardColumn[]; onMove: (columnId: string, position: number) => Promise<void>; onClose: () => void
}) {
  const [columnId, setColumnId] = useState(card.column_id)
  const [position, setPosition] = useState(String(card.position + 1))
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [closing, setClosing] = useState(false)
  const [discard, setDiscard] = useState(false)
  const name = useId()
  const column = columns.find((item) => item.id === columnId)
  const max = maxPosition(column, card)
  const numeric = Number(position)
  const valid = Boolean(column) && Number.isInteger(numeric) && numeric >= 1 && numeric <= max
  const changed = columnId !== card.column_id || numeric !== card.position + 1

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!valid || !changed || pending) return
    setPending(true)
    setError('')
    try {
      await onMove(columnId, numeric - 1)
      setClosing(true)
    } catch (failure) {
      setError(api.taskError(failure, 'переместить карточку'))
    } finally {
      setPending(false)
    }
  }

  return (
    <Dialog title={discard ? 'Закрыть без сохранения?' : 'Переместить карточку'} onClose={onClose}
      busy={pending} closing={closing} onClosed={onClose}
      beforeDismiss={() => {
        if (discard) { setDiscard(false); return false }
        if (changed) { setDiscard(true); return false }
        setClosing(true)
        return false
      }}>
      {discard ? <div className="form-stack">
        <p>Изменения положения карточки не сохранены.</p>
        <div className="dialog-actions">
          <button type="button" className="button button-secondary" onClick={() => setDiscard(false)}>Продолжить редактирование</button>
          <button type="button" className="button button-danger" onClick={() => setClosing(true)}>Закрыть без сохранения</button>
        </div>
      </div> : <form className="form-stack" onSubmit={submit}>
        <p>«{card.task.title}»</p>
        <div className="field">
          <label id={`${name}-column-label`} htmlFor={`${name}-column`}>Колонка</label>
          <TaskSelect id={`${name}-column`} disabled={pending} value={columnId}
            options={[...(!column ? [{ value: columnId, label: 'Колонка больше недоступна', disabled: true }] : []),
              ...columns.map(({id, name}) => ({value: id, label: name}))]} onChange={(id) => {
            setColumnId(id)
            setError('')
            setPosition(String(maxPosition(columns.find((item) => item.id === id), card)))
          }} />
        </div>
        <div className="field">
          <label htmlFor={`${name}-position`}>Позиция</label>
          <input id={`${name}-position`} type="number" min={1} max={max} step={1} required value={position} disabled={pending}
            aria-describedby={`${name}-hint`} onChange={(event) => { setPosition(event.target.value); setError('') }} />
          <p id={`${name}-hint`} className="text-secondary-text">1 — в начало. Последняя позиция: {max}.</p>
        </div>
        {error && <p className="error-notice" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="button button-secondary" disabled={pending}
            onClick={() => changed ? setDiscard(true) : setClosing(true)}>Отмена</button>
          <button className="button button-primary" disabled={pending || !valid || !changed}>Переместить</button>
        </div>
      </form>}
    </Dialog>
  )
}

export function DeleteCardDialog({ card, onDelete, onClose, busy, afterDelete }: {
  card: BoardCard; onDelete: () => Promise<void>; onClose: () => void; busy: boolean; afterDelete: () => void
}) {
  return (
    <ConfirmDialog title="Удалить карточку с доски?" label="Удалить карточку" action="удалить карточку" busy={busy}
      description={<p>Карточка «{card.task.title}» исчезнет с этой доски. Если это последнее размещение задачи, задача будет удалена полностью.</p>}
      onClose={onClose} onConfirm={onDelete} afterConfirm={afterDelete} describeError={(failure) => api.taskError(failure, 'удалить карточку')} />
  )
}
