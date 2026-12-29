import { useDraggable } from '@dnd-kit/core'
import { X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useState, type ComponentType, type FormEvent, type ReactNode } from 'react'
import { useOutletContext } from 'react-router-dom'
import { ApiError } from '../api/client'
import * as api from '../api/tasks'
import type { WorkspaceContext } from '../components/AppShell'
import { ConfirmDialog } from './Dialogs'
import { PlaceTaskDialog } from './PlaceTaskDialog'
import { InboxTaskCard, type InboxDragHandle } from './TaskCard'
import { TaskDetails } from './TaskDetails'
import { TransitionNotice } from './TransitionNotice'
import { useProtectedRequest } from '../hooks/protectedRequest'
import { useInbox, useTaskData } from '../hooks/taskData'
import type { TaskDetail } from '../types/api'

type InboxAction = 'edit' | 'place' | 'delete'
const emptyInbox: TaskDetail[] = []

interface InboxDragState {
  handle?: InboxDragHandle
  dragging: boolean
}

// Inside a board DndContext (via the panel portal) this item registers the row
// as draggable; outside any context it renders children unchanged.
export function InboxDragItem({ task, children }: {
  task: TaskDetail; children: (state: InboxDragState) => ReactNode
}) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, isDragging } = useDraggable({
    id: `inbox:${task.id}`,
    data: { kind: 'inbox', task },
  })
  return <div ref={setNodeRef} data-inbox-dragging={isDragging}>
    {children({ handle: { attributes, listeners, setActivatorNodeRef }, dragging: isDragging })}
  </div>
}

const InboxStaticItem = ({ children }: { task: TaskDetail; children: (state: InboxDragState) => ReactNode }) =>
  <>{children({ dragging: false })}</>

export const InboxDragContext = createContext<ComponentType<{
  task: TaskDetail; children: (state: InboxDragState) => ReactNode
}>>(InboxStaticItem)

function InboxList({ tasks, select }: { tasks: TaskDetail[]; select: (task: TaskDetail, action: InboxAction) => void }) {
  const [rows, setRows] = useState(tasks)
  const Drag = useContext(InboxDragContext)
  const active = new Set(tasks.map(({ id }) => id))
  useLayoutEffect(() => {
    setRows((previous) => {
      const latest = new Map(tasks.map((task) => [task.id, task]))
      const existing = previous.map((task) => {
        const updated = latest.get(task.id)
        latest.delete(task.id)
        return updated ?? task
      })
      return [...latest.values(), ...existing]
    })
    const timer = window.setTimeout(() => {
      const visible = new Set(tasks.map(({ id }) => id))
      setRows((previous) => previous.filter(({ id }) => visible.has(id)))
    }, matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 180)
    return () => window.clearTimeout(timer)
  }, [tasks])

  return <ul className="inbox-list" aria-label="Личные задачи">
    {rows.map((task) => <li key={task.id} className="inbox-row" data-leaving={!active.has(task.id)} inert={!active.has(task.id)}>
      <Drag task={task}>
        {({ handle }: InboxDragState) => <div data-inbox-id={task.id}><InboxTaskCard task={task} drag={handle}
          onOpen={() => select(task, 'edit')} onPlace={() => select(task, 'place')} onDelete={() => select(task, 'delete')} /></div>}
      </Drag>
    </li>)}
  </ul>
}

export function InboxSection({ className = 'inbox-content' }: { className?: string }) {
  const { userId } = useOutletContext<WorkspaceContext>()
  const query = useInbox(userId)
  const cache = useTaskData(userId)
  const request = useProtectedRequest()
  const fieldId = useId()
  const [title, setTitle] = useState('')
  const [creating, setCreating] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [selection, setSelection] = useState<{ id: string; action: InboxAction }>()
  const close = useCallback(() => setSelection(undefined), [])
  const tasks = query.data ?? emptyInbox
  const task = tasks.find(({ id }) => id === selection?.id)

  useEffect(() => {
    if (selection && query.isSuccess && !task) close()
  }, [selection, query.isSuccess, task, close])

  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(''), 3200)
    return () => window.clearTimeout(timer)
  }, [notice])

  async function create(event: FormEvent) {
    event.preventDefault()
    if (!title.trim() || creating) return
    setCreating(true)
    setError('')
    try {
      cache.updateInbox(await request(() => api.createTask(title.trim())))
      setTitle('')
      void query.refetch()
    } catch (failure) {
      setError(api.taskError(failure, 'создать задачу'))
    } finally {
      setCreating(false)
    }
  }

  async function remove(target: TaskDetail) {
    setDeleting(true)
    try {
      await request(() => api.deleteTask(target.id))
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) void query.refetch()
      throw failure
    } finally {
      setDeleting(false)
    }
  }

  function removeFromInbox(target: TaskDetail, deleted = false) {
    close()
    if (deleted) cache.update(target.id, null)
    cache.updateInbox(target, true)
    void cache.refresh()
  }

  return <section className={className} aria-label="Личные входящие">
    <form className="inbox-form" onSubmit={create}>
      <label className="sr-only" htmlFor={fieldId}>Название новой задачи</label>
      <input id={fieldId} className="inbox-add-input" placeholder="Добавить карточку" value={title} disabled={creating} required
        onChange={(event) => { setTitle(event.target.value); setError('') }} />
      <div className="inline-reveal" data-expanded={Boolean(title.trim())} inert={!title.trim()}>
        <div className="inbox-actions">
          <button className="button button-primary flex-1" disabled={creating || !title.trim()}>
            {creating ? 'Добавляем…' : 'Добавить карточку'}
          </button>
          <button type="button" className="icon-button" aria-label="Очистить название" title="Очистить"
            onClick={() => { setTitle(''); setError('') }}><X /></button>
        </div>
      </div>
    </form>
    <TransitionNotice className="inbox-error" error message={error} />
    {query.isPending && <p role="status">Загружаем входящие…</p>}
    {query.isError && <div role="alert" className="error-notice">
      <p>{api.taskError(query.error, 'загрузить входящие')}{query.data ? ' Показаны последние загруженные данные.' : ''}</p>
      <button type="button" className="text-button" disabled={query.isFetching} onClick={() => { void query.refetch() }}>Повторить загрузку</button>
    </div>}
    <InboxList tasks={tasks} select={(target, action) => setSelection({ id: target.id, action })} />
    <TransitionNotice className="text-secondary-text" message={query.data && !tasks.length ? 'Во входящих пока нет задач.' : ''} />
    <TransitionNotice className="inbox-status surface success" message={notice} />
    {task && selection?.action === 'edit' && <TaskDetails key={task.id} task={task} onClose={close}
      onSave={async (changes) => {
        try {
          const updated = await request(() => api.updateTask(task.id, changes))
          if (updated.is_inbox) cache.updateInbox(updated)
          else removeFromInbox(task)
        } catch (failure) {
          if (failure instanceof ApiError && failure.status === 404) void query.refetch()
          throw failure
        }
      }} onDelete={() => remove(task)} afterDelete={() => removeFromInbox(task, true)}
      extra={(leave) => <button className="button button-secondary justify-self-start" type="button"
        onClick={() => leave(() => setSelection({ id: task.id, action: 'place' }))}>Распределить на доску</button>} />}
    {task && selection?.action === 'delete' && <ConfirmDialog title="Удалить задачу из входящих?"
      busy={deleting} action="удалить задачу" label="Удалить задачу" onClose={close}
      description={<p>Задача «{task.title}» будет удалена без возможности восстановления.</p>}
      onConfirm={() => remove(task)} afterConfirm={() => removeFromInbox(task, true)} />}
    {task && selection?.action === 'place' && <PlaceTaskDialog task={task} userId={userId} onClose={close}
      onConflict={() => { void query.refetch() }} onPlaced={() => {
        removeFromInbox(task)
        setNotice('Задача размещена на доске.')
      }} />}
  </section>
}
