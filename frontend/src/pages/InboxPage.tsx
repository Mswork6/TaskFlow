import { useCallback, useEffect, useId, useLayoutEffect, useState, type FormEvent } from 'react'
import { useLocation, useOutletContext } from 'react-router-dom'
import { ApiError } from '../api/client'
import * as api from '../api/tasks'
import type { WorkspaceContext } from '../components/AppShell'
import { ConfirmDialog } from '../components/Dialogs'
import { PlaceTaskDialog } from '../components/PlaceTaskDialog'
import { InboxTaskCard } from '../components/TaskCard'
import { TaskDetails } from '../components/TaskDetails'
import { TransitionNotice } from '../components/TransitionNotice'
import { useProtectedRequest } from '../hooks/protectedRequest'
import { useInbox, useTaskData } from '../hooks/taskData'
import type { TaskDetail } from '../types/api'
import { WorkspacePage } from './WorkspacePages'

type InboxAction = 'edit' | 'place' | 'delete'
const emptyInbox: TaskDetail[] = []

function InboxList({ tasks, select }: { tasks: TaskDetail[]; select: (task: TaskDetail, action: InboxAction) => void }) {
  const [rows, setRows] = useState(tasks)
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
      <div><InboxTaskCard task={task} onOpen={() => select(task, 'edit')} onPlace={() => select(task, 'place')}
        onDelete={() => select(task, 'delete')} /></div>
    </li>)}
  </ul>
}

export function InboxPage() {
  const { userId } = useOutletContext<WorkspaceContext>()
  const { state } = useLocation()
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

  async function remove(task: TaskDetail) {
    setDeleting(true)
    try {
      await request(() => api.deleteTask(task.id))
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) void query.refetch()
      throw failure
    } finally {
      setDeleting(false)
    }
  }

  function removeFromInbox(task: TaskDetail, deleted = false) {
    close()
    if (deleted) cache.update(task.id, null)
    cache.updateInbox(task, true)
    void cache.refresh()
  }

  return <WorkspacePage title="Входящие">
    <section className="inbox-content" aria-label="Личные входящие">
      {state?.unavailable && <p className="inline-notice" role="status">Доска больше недоступна.</p>}
      <form className="inbox-form field" onSubmit={create}>
        <label className="sr-only" htmlFor={fieldId}>Название новой задачи</label>
        <input id={fieldId} placeholder="Название задачи" value={title} disabled={creating} required
          onChange={(event) => { setTitle(event.target.value); setError('') }} />
        <button className="button button-primary" disabled={creating || !title.trim()}>{creating ? 'Добавляем…' : 'Добавить задачу'}</button>
      </form>
      <TransitionNotice className="inbox-error" error message={error} />
      {query.isPending && <p role="status">Загружаем входящие…</p>}
      {query.isError && <div role="alert" className="error-notice">
        <p>{api.taskError(query.error, 'загрузить входящие')}{query.data ? ' Показаны последние загруженные данные.' : ''}</p>
        <button type="button" className="text-button" disabled={query.isFetching} onClick={() => { void query.refetch() }}>Повторить загрузку</button>
      </div>}
      <InboxList tasks={tasks} select={(task, action) => setSelection({ id: task.id, action })} />
      <TransitionNotice className="text-secondary-text" message={query.data && !tasks.length ? 'Во входящих пока нет задач.' : ''} />
      <TransitionNotice className="inbox-status surface success" message={notice} />
    </section>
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
  </WorkspacePage>
}
