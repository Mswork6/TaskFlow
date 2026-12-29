import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { taskError } from '../api/tasks'
import type { Task, TaskChanges, User } from '../types/api'
import { Confirmation, Dialog } from './Dialogs'
import { TaskDate, TaskSelect } from './TaskFields'
import { TransitionNotice } from './TransitionNotice'

export const priorityLabels = { low: 'Низкий', medium: 'Средний', high: 'Высокий' }

type Fields = Pick<Task, 'title' | 'description' | 'priority' | 'due_date' | 'assignee_id'>

interface Assignment {
  boardId: string
  candidates: User[]
  ready: boolean
  notice?: ReactNode
}

interface TaskDetailsProps {
  task: Task
  assignment?: Assignment
  notice?: ReactNode
  onSave: (changes: TaskChanges) => Promise<void>
  onDelete?: () => Promise<void>
  afterDelete?: () => void
  onClose: () => void
  extra?: (leave: (after: () => void) => void) => ReactNode
}

export function TaskDetails({ task, assignment, notice, onSave, onDelete, afterDelete, onClose, extra }: TaskDetailsProps) {
  const [draft, setDraft] = useState<Partial<Fields>>({})
  const [view, setView] = useState<'edit' | 'discard' | 'delete'>('edit')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [closing, setClosing] = useState(false)
  const closeAction = useRef<() => void>(onClose)
  const fields = { ...task, ...draft }
  const prefix = useId()
  const general: Omit<TaskChanges, 'assignee_id' | 'board_id'> = {}
  if (fields.title.trim() !== task.title) general.title = fields.title.trim()
  if (fields.description !== task.description) general.description = fields.description?.trim() ? fields.description : null
  if (fields.priority !== task.priority) general.priority = fields.priority
  if (fields.due_date !== task.due_date) general.due_date = fields.due_date
  const changes: TaskChanges = assignment && fields.assignee_id !== task.assignee_id
    ? { ...general, assignee_id: fields.assignee_id, board_id: assignment.boardId }
    : general
  const dirty = Object.keys(changes).length > 0
  // A realtime refresh replaces `task` while this dialog is open. Without local
  // edits the fields silently show the fresh values; with a draft the user keeps
  // their input and decides when to re-read.
  const seenUpdate = useRef(task.updated_at)
  const [remoteChanged, setRemoteChanged] = useState(false)
  useEffect(() => {
    if (task.updated_at === seenUpdate.current) return
    seenUpdate.current = task.updated_at
    if (dirtyRef.current) setRemoteChanged(true)
  }, [task.updated_at])
  useEffect(() => {
    if (!dirty) setRemoteChanged(false)
  }, [dirty])
  const outside = assignment && task.assignee_id && !assignment.candidates.some(({ id }) => id === task.assignee_id)
  const eligible = !assignment || changes.assignee_id === undefined || (assignment.ready &&
    (changes.assignee_id === null || assignment.candidates.some(({ id }) => id === changes.assignee_id)))

  function setField<K extends keyof Fields>(field: K, value: Fields[K]) {
    setDraft((current) => {
      const next = { ...current, [field]: value }
      if (value === task[field]) delete next[field]
      return next
    })
    setSaved(false)
    setError('')
  }

  const dirtyRef = useRef(false)
  dirtyRef.current = dirty

  function leave(after: () => void) {
    closeAction.current = after
    if (dirty) setView('discard')
    else setClosing(true)
  }

  function requestClose() {
    if (view !== 'edit') setView('edit')
    else leave(onClose)
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (!dirty || !fields.title.trim() || !eligible || pending) return
    setPending(true)
    setError('')
    setSaved(false)
    try {
      await onSave(changes)
      setDraft({})
      setSaved(true)
    } catch (failure) {
      setError(taskError(failure, 'сохранить задачу'))
    } finally {
      setPending(false)
    }
  }

  return (
    <Dialog title={view === 'delete' ? 'Удалить задачу целиком?' : view === 'discard' ? 'Закрыть без сохранения?' : 'Задача'}
      onClose={requestClose} busy={pending} closing={closing} onClosed={closeAction.current} wide>
      {notice}
      {view === 'discard' && (
        <div className="form-stack">
          <p>Изменения в задаче не сохранены. Вернитесь к редактированию, чтобы сохранить их.</p>
          <div className="dialog-actions">
            <button className="button button-secondary" onClick={() => setView('edit')}>Продолжить редактирование</button>
            <button className="button button-danger" onClick={() => setClosing(true)}>Закрыть без сохранения</button>
          </div>
        </div>
      )}
      {view === 'delete' && onDelete && (
        <Confirmation label="Удалить задачу целиком" action="удалить задачу целиком"
          description={task.is_inbox ? <p>Задача «{task.title}» будет удалена из входящих без возможности восстановления.</p>
            : <p>Задача «{task.title}» и все её размещения будут удалены без возможности восстановления.</p>}
          onClose={() => setView('edit')} onConfirm={async () => {
            setPending(true)
            try { await onDelete() } finally { setPending(false) }
          }} afterConfirm={afterDelete ?? onClose} describeError={(failure) => taskError(failure, 'удалить задачу целиком')} />
      )}
      {view === 'edit' && (
        <form className="form-stack task-editor" onSubmit={save}>
          {remoteChanged && <div className="inline-notice" role="status">
            <p>Задача изменена другим пользователем. Введённые вами значения не перезаписаны.</p>
            <button type="button" className="text-button"
              onClick={() => { setDraft({}); setSaved(false) }}>Показать актуальные данные</button>
          </div>}
          <div className="field">
            <label htmlFor={`${prefix}-title`}>Название</label>
            <input id={`${prefix}-title`} autoFocus required value={fields.title} disabled={pending}
              onChange={(event) => setField('title', event.target.value)} />
          </div>
          <div className="field">
            <label htmlFor={`${prefix}-description`}>Описание</label>
            <textarea id={`${prefix}-description`} rows={5} disabled={pending} value={fields.description ?? ''}
              onChange={(event) => setField('description', event.target.value || null)} />
          </div>
          <div className="task-fields">
            <div className="field">
              <label id={`${prefix}-priority-label`} htmlFor={`${prefix}-priority`}>Приоритет</label>
              <TaskSelect id={`${prefix}-priority`} disabled={pending} value={fields.priority ?? ''}
                options={[{ value: '', label: 'Не задан' }, ...Object.entries(priorityLabels).map(([value, label]) => ({ value, label }))]}
                onChange={(value) => setField('priority', (value || null) as Task['priority'])} />
            </div>
            <div className="field">
              <label id={`${prefix}-due-date-label`} htmlFor={`${prefix}-due-date`}>Срок выполнения</label>
              <TaskDate id={`${prefix}-due-date`} value={fields.due_date} disabled={pending}
                onChange={(value) => setField('due_date', value)} />
            </div>
          </div>
          {assignment && (
            <div className="field">
              <label id={`${prefix}-assignee-label`} htmlFor={`${prefix}-assignee`}>Исполнитель</label>
              <TaskSelect id={`${prefix}-assignee`} disabled={pending || !assignment.ready} value={fields.assignee_id ?? ''}
                options={[
                  { value: '', label: 'Не назначен' },
                  ...(outside ? [{ value: task.assignee_id!, label: task.assignee?.email ?? 'Текущий исполнитель' }] : []),
                  ...(!eligible && fields.assignee_id !== task.assignee_id && fields.assignee_id &&
                    !assignment.candidates.some(({ id }) => id === fields.assignee_id)
                    ? [{ value: fields.assignee_id, label: 'Недоступный исполнитель', disabled: true }] : []),
                  ...assignment.candidates.map(({ id, email }) => ({ value: id, label: email })),
                ]} onChange={(value) => setField('assignee_id', value || null)} />
              {outside && assignment.ready && <p className="text-secondary-text">Текущий исполнитель не входит в состав этой доски.</p>}
              {!eligible && <p className="error-notice" role="alert">Выберите исполнителя из актуального состава или снимите назначение.</p>}
              {assignment.notice}
            </div>
          )}
          {extra?.(leave)}
          <div className="editor-notice-slot">
            <TransitionNotice className={error ? '' : 'success'} error={Boolean(error)}
              message={error || (saved ? 'Изменения сохранены.' : '')} />
          </div>
          <div className="task-editor-actions">
            {onDelete && <button type="button" className="button danger-text task-delete" disabled={pending}
              onClick={() => setView('delete')}>Удалить задачу целиком</button>}
            <button type="button" className="button button-secondary" disabled={pending} onClick={requestClose}>Отмена</button>
            <button className="button button-primary" disabled={pending || !dirty || !fields.title.trim() || !eligible}>
              {pending ? 'Сохраняем…' : 'Сохранить'}
            </button>
          </div>
        </form>
      )}
    </Dialog>
  )
}
