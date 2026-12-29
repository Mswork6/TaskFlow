import { X } from 'lucide-react'
import { createContext, useContext, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { boardError } from '../api/boards'

export const DialogNotice = createContext<ReactNode>(null)

export function Dialog({ title, onClose, children, busy = false, wide = false }: {
  title: string; onClose: () => void; children: ReactNode; busy?: boolean; wide?: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const notice = useContext(DialogNotice)
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => { element?.close() }
  }, [])
  return (
    <dialog ref={dialog} className={wide ? 'dialog surface task-dialog' : 'dialog surface'} aria-labelledby={titleId}
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose() }}>
      <header className="dialog-header">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="icon-button" aria-label="Закрыть диалог" disabled={busy} onClick={onClose}><X /></button>
      </header>
      <div className="dialog-content">{notice}{children}</div>
    </dialog>
  )
}

interface NameFormProps {
  initial?: string
  action: string
  submitLabel: string
  onSave: (name: string) => Promise<void>
  onClose: () => void
  children?: ReactNode
  describeError?: (failure: unknown) => string
  resetOnSave?: boolean
}

export function NameForm({ initial = '', action, submitLabel, onSave, onClose, children, describeError, resetOnSave }: NameFormProps) {
  const [name, setName] = useState(initial)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const inputId = useId()
  const input = useRef<HTMLInputElement>(null)
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (pending) return
    if (!name.trim()) {
      setError('Введите название.')
      return
    }
    setPending(true)
    setError('')
    try {
      await onSave(name.trim())
      if (resetOnSave) {
        setName('')
        requestAnimationFrame(() => input.current?.focus())
      }
    } catch (failure) {
      setError(describeError ? describeError(failure) : boardError(failure, action))
    } finally {
      setPending(false)
    }
  }
  return (
    <form className="form-stack" onSubmit={submit} noValidate>
      <div className="field">
        <label htmlFor={inputId}>Название</label>
        <input id={inputId} ref={input} required autoFocus value={name} disabled={pending}
          aria-describedby={error ? `${inputId}-error` : undefined}
          onChange={(event) => { setName(event.target.value); setError('') }} />
      </div>
      {children}
      {error && <p id={`${inputId}-error`} className="error-notice" role="alert">{error}</p>}
      <div className="dialog-actions">
        <button type="button" className="button button-secondary" onClick={onClose} disabled={pending}>Отмена</button>
        <button className="button button-primary" disabled={pending}>{pending ? 'Сохраняем…' : submitLabel}</button>
      </div>
    </form>
  )
}

export function Confirmation({ description, label, action, onConfirm, onClose, danger = true, describeError }: {
  description: ReactNode; label: string; action: string; onConfirm: () => Promise<void>
  onClose: () => void; danger?: boolean; describeError?: (failure: unknown) => string
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function confirm() {
    if (pending) return
    setPending(true)
    setError('')
    try {
      await onConfirm()
    } catch (failure) {
      setError(describeError ? describeError(failure) : boardError(failure, action))
    } finally {
      setPending(false)
    }
  }
  return (
    <div className="form-stack">
      <div>{description}</div>
      {error && <p className="error-notice" role="alert">{error}</p>}
      <div className="dialog-actions">
        <button type="button" autoFocus className="button button-secondary" onClick={onClose} disabled={pending}>Отмена</button>
        <button type="button" className={`button ${danger ? 'button-danger' : 'button-primary'}`}
          onClick={() => { void confirm() }} disabled={pending}>{pending ? 'Выполняем…' : label}</button>
      </div>
    </div>
  )
}

export function ConfirmDialog({ title, busy, ...props }: { title: string; busy: boolean } & Parameters<typeof Confirmation>[0]) {
  return <Dialog title={title} onClose={props.onClose} busy={busy}><Confirmation {...props} /></Dialog>
}
