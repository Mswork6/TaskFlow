import { Ellipsis } from 'lucide-react'
import { useEffect, useRef } from 'react'

interface Action {
  label: string
  run: () => void
  disabled?: boolean
  danger?: boolean
}

export function ActionMenu({ label, actions, disabled, inScroll }: {
  label: string; actions: Action[]; disabled?: boolean; inScroll?: boolean
}) {
  const details = useRef<HTMLDetailsElement>(null)
  const summary = useRef<HTMLElement>(null)
  useEffect(() => {
    function closeOutside(event: PointerEvent) {
      if (details.current && event.target instanceof Node && !details.current.contains(event.target)) {
        details.current.open = false
      }
    }
    document.addEventListener('pointerdown', closeOutside)
    return () => document.removeEventListener('pointerdown', closeOutside)
  }, [])
  function close() {
    if (details.current) details.current.open = false
    summary.current?.focus()
  }
  return (
    <details ref={details} className="action-menu" onToggle={(event) => {
      if (inScroll && event.currentTarget.open) {
        event.currentTarget.querySelector('.action-menu-items')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      }
    }} onKeyDown={(event) => {
      if (event.key === 'Escape' && details.current?.open) {
        event.stopPropagation()
        close()
      }
    }}>
      <summary ref={summary} className="icon-button" aria-label={label} title={label}
        aria-disabled={disabled} onClick={(event) => { if (disabled) event.preventDefault() }}>
        <Ellipsis />
      </summary>
      <div className="action-menu-items">
        {actions.map((action) => (
          <button type="button" key={action.label} disabled={disabled || action.disabled}
            className={action.danger ? 'danger-text' : undefined} onClick={() => { close(); action.run() }}>
            {action.label}
          </button>
        ))}
      </div>
    </details>
  )
}
