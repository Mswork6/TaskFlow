import { X } from 'lucide-react'
import { createContext, useContext, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { boardError } from '../api/boards'

export const DialogNotice = createContext<ReactNode>(null)
export const DialogExit = createContext<(after: () => void) => void>((after) => after())
const DialogDismiss = createContext<(() => void) | null>(null)

export function DialogCancel({ disabled }: { disabled: boolean }) {
  const dismiss = useContext(DialogDismiss)
  return <button type="button" className="button button-secondary" disabled={disabled} onClick={dismiss ?? undefined}>Отмена</button>
}

export function Dialog({ title, onClose, children, busy = false, wide = false, closing = false, onClosed, beforeDismiss }: {
  title: string; onClose: () => void; children: ReactNode; busy?: boolean; wide?: boolean
  closing?: boolean; onClosed?: () => void
  beforeDismiss?: () => boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const notice = useContext(DialogNotice)
  const pointerOnBackdrop = useRef(false)
  const [exit, setExit] = useState<{ after: () => void }>()
  const [discard, setDiscard] = useState(false)
  const leaving = closing || Boolean(exit)
  // The completion callback lives in a ref: re-renders during the closing
  // animation (for example from realtime refreshes) must not restart the timer.
  const closedCallback = useRef<(() => void) | undefined>(onClosed)
  closedCallback.current = onClosed
  const beginExit = (after: () => void) => setExit((current) => current ?? { after })
  function dismiss() {
    if (busy || leaving) return
    if (beforeDismiss && !beforeDismiss()) return
    if (onClosed) onClose()
    else if (discard) setDiscard(false)
    else if (dialog.current?.querySelector('form[data-dirty="true"]')) setDiscard(true)
    else beginExit(onClose)
  }
  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => { element?.close() }
  }, [])
  useEffect(() => {
    if (!exit && !closing) return
    const after = exit?.after ?? (() => closedCallback.current?.())
    const duration = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 200
    let fired = false
    const timer = window.setTimeout(() => { fired = true; after() }, duration)
    return () => {
      window.clearTimeout(timer)
      // Unmounting mid-animation (the referenced data was refreshed away, for
      // example by a realtime update) must still complete the close exactly once.
      if (!fired) after()
    }
  }, [closing, exit])
  function outside(event: { target: EventTarget; currentTarget: HTMLDialogElement; clientX: number; clientY: number }) {
    if (event.target !== event.currentTarget) return false
    const rect = event.currentTarget.getBoundingClientRect()
    return event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom
  }
  return (
    <dialog ref={dialog} className={wide ? 'dialog surface task-dialog' : 'dialog surface'} aria-labelledby={titleId}
      data-closing={leaving}
      onPointerDown={(event) => { pointerOnBackdrop.current = outside(event) }}
      onClick={(event) => {
        if (pointerOnBackdrop.current && outside(event)) dismiss()
        pointerOnBackdrop.current = false
      }}
      onCancel={(event) => { event.preventDefault(); dismiss() }}>
      <header className="dialog-header">
        <h2 id={titleId}>{discard ? 'Закрыть без сохранения?' : title}</h2>
        <button type="button" className="icon-button" aria-label="Закрыть диалог" disabled={busy || leaving} onClick={dismiss}><X /></button>
      </header>
      <div className="dialog-content" inert={leaving}>
        <div hidden={discard}><DialogDismiss.Provider value={dismiss}>
          <DialogExit.Provider value={beginExit}>{notice}{children}</DialogExit.Provider>
        </DialogDismiss.Provider></div>
        {discard && <div className="form-stack">
          <p>В форме есть несохранённые изменения.</p>
          <div className="dialog-actions">
            <button type="button" autoFocus className="button button-secondary" onClick={() => setDiscard(false)}>Продолжить редактирование</button>
            <button type="button" className="button button-danger" onClick={() => beginExit(onClose)}>Закрыть без сохранения</button>
          </div>
        </div>}
      </div>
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
  sequential?: boolean
  /** Inline mode: hide the visible label and slim down the actions. */
  compact?: boolean
}

export function NameForm({ initial = '', action, submitLabel, onSave, onClose, children, describeError, sequential, compact }: NameFormProps) {
  const dismiss = useContext(DialogDismiss)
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
    let repeat = false
    try {
      await onSave(name.trim())
      if (sequential) {
        // Keep the form open for the next entry; the title is cleared only on success.
        setName('')
        setError('')
        repeat = true
        return
      }
    } catch (failure) {
      setError(describeError ? describeError(failure) : boardError(failure, action))
    } finally {
      setPending(false)
      if (repeat) {
        // The input stays disabled until this state change renders; focus afterwards.
        requestAnimationFrame(() => input.current?.focus({ preventScroll: true }))
      }
    }
  }
  return (
    <form className={compact ? 'form-stack gap-2' : 'form-stack'} data-dirty={name !== initial} onSubmit={submit} noValidate>
      <div className="field">
        <label className={compact ? 'sr-only' : undefined} htmlFor={inputId}>Название</label>
        <input id={inputId} ref={input} required autoFocus value={name} disabled={pending}
          aria-describedby={error ? `${inputId}-error` : undefined}
          onChange={(event) => { setName(event.target.value); setError('') }} />
      </div>
      {children}
      {error && <p id={`${inputId}-error`} className="error-notice" role="alert">{error}</p>}
      <div className={compact ? 'dialog-actions justify-end' : 'dialog-actions'}>
        <button type="button" className="button button-secondary" onClick={dismiss ?? onClose} disabled={pending}>Отмена</button>
        <button className="button button-primary" disabled={pending}>{pending ? 'Сохраняем…' : submitLabel}</button>
      </div>
    </form>
  )
}

export function Confirmation({ description, label, action, onConfirm, onClose, danger = true, describeError, afterConfirm }: {
  description: ReactNode; label: string; action: string; onConfirm: () => Promise<void>
  onClose: () => void; danger?: boolean; describeError?: (failure: unknown) => string
  afterConfirm?: () => void
}) {
  const exit = useContext(DialogExit)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  async function confirm() {
    if (pending) return
    setPending(true)
    setError('')
    try {
      await onConfirm()
      if (afterConfirm) exit(afterConfirm)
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
  const [closing, setClosing] = useState(false)
  return <Dialog title={title} onClose={() => setClosing(true)} busy={busy} closing={closing} onClosed={props.onClose}>
    <Confirmation {...props} onClose={() => setClosing(true)} />
  </Dialog>
}
