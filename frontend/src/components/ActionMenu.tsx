import { Ellipsis } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { FloatingPanel } from './FloatingPanel'

interface Action {
  label: string
  run: () => void
  disabled?: boolean
  danger?: boolean
}

export function ActionMenu({ label, actions, disabled }: {
  label: string; actions: Action[]; disabled?: boolean
}) {
  const anchor = useRef<HTMLButtonElement>(null)
  const id = useId()
  const [open, setOpen] = useState(false)
  function close(restoreFocus = false) {
    setOpen(false)
    if (restoreFocus) anchor.current?.focus()
  }
  function focusItem(last = false) {
    requestAnimationFrame(() => {
      const items = document.getElementById(id)?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')
      if (items?.length) items[last ? items.length - 1 : 0].focus()
    })
  }

  return (
    <div className="action-menu">
      <button ref={anchor} type="button" className="icon-button" aria-label={label} title={label}
        aria-expanded={open} aria-controls={id} aria-haspopup="menu" aria-disabled={disabled}
        onClick={() => { if (!disabled) { setOpen(!open); if (!open) focusItem() } }}
        onKeyDown={(event) => {
          if (disabled || !['ArrowDown', 'ArrowUp'].includes(event.key)) return
          event.preventDefault()
          setOpen(true)
          focusItem(event.key === 'ArrowUp')
        }}>
        <Ellipsis />
      </button>
      <FloatingPanel anchor={anchor} open={open} align="end" id={id} role="menu" aria-label={label}
        className="action-menu-items" onDismiss={close} onKeyDown={(event) => {
          if (event.key === 'Tab') { close(true); return }
          if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
          event.preventDefault()
          const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'))
          const index = items.indexOf(document.activeElement as HTMLButtonElement)
          const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1
            : (index + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
          items[next]?.focus()
        }}>
        {actions.map((action) => (
          <button type="button" role="menuitem" tabIndex={-1} key={action.label} disabled={disabled || action.disabled}
            className={action.danger ? 'danger-text' : undefined} onClick={() => { close(true); action.run() }}>
            {action.label}
          </button>
        ))}
      </FloatingPanel>
    </div>
  )
}
