import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { FloatingPanel } from './FloatingPanel'

interface Option {
  value: string
  label: string
  disabled?: boolean
}

export function TaskSelect({ id, value, options, disabled, onChange }: {
  id: string; value: string; options: Option[]; disabled: boolean; onChange: (value: string) => void
}) {
  const anchor = useRef<HTMLButtonElement>(null)
  const listId = useId()
  const [open, setOpen] = useState(false)
  const [highlight, setHighlight] = useState(0)
  const enabled = options.flatMap((option, index) => option.disabled ? [] : [index])
  const selected = options.findIndex((option) => option.value === value)

  useEffect(() => {
    if (open) document.getElementById(`${listId}-${highlight}`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [listId, open, highlight])

  function dismiss(restoreFocus: boolean) {
    setOpen(false)
    if (restoreFocus) anchor.current?.focus()
  }
  function select(index: number) {
    const option = options[index]
    if (!option || option.disabled) return
    onChange(option.value)
    dismiss(true)
  }
  function keyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (!enabled.length) return
    const key = event.key
    if (key === 'Tab') { dismiss(false); return }
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter', ' '].includes(key)) return
    event.preventDefault()
    if (!open) {
      setHighlight(enabled.includes(selected) ? selected : enabled[0])
      setOpen(true)
      return
    }
    if (key === 'Enter' || key === ' ') { select(highlight); return }
    const current = enabled.indexOf(highlight)
    const next = key === 'Home' ? 0 : key === 'End' ? enabled.length - 1
      : Math.max(0, Math.min(enabled.length - 1, current + (key === 'ArrowUp' ? -1 : 1)))
    setHighlight(enabled[next])
  }

  return (
    <>
      <button ref={anchor} id={id} type="button" role="combobox" className="task-field-trigger" disabled={disabled}
        aria-labelledby={`${id}-label`} aria-expanded={open} aria-controls={listId}
        aria-activedescendant={open ? `${listId}-${highlight}` : undefined} onKeyDown={keyDown}
        onClick={() => {
          setHighlight(enabled.includes(selected) ? selected : (enabled[0] ?? 0))
          setOpen(!open)
        }}>
        <span>{options[selected]?.label ?? 'Выберите значение'}</span><ChevronDown aria-hidden />
      </button>
      <FloatingPanel anchor={anchor} open={open && !disabled} onDismiss={dismiss} id={listId}
        className="task-select-options" role="listbox" aria-labelledby={`${id}-label`}>
        {options.map((option, index) => <button key={option.value} id={`${listId}-${index}`} type="button"
          role="option" tabIndex={-1} aria-selected={option.value === value} disabled={option.disabled}
          data-highlight={index === highlight} onMouseDown={(event) => event.preventDefault()} onClick={() => select(index)}>
          {option.label}
        </button>)}
      </FloatingPanel>
    </>
  )
}

const monthFormat = new Intl.DateTimeFormat('ru-RU', { month: 'long', year: 'numeric', timeZone: 'UTC' })
const dayFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'long', timeZone: 'UTC' })
const weeks = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const dayKey = (date: Date) => date.toISOString().slice(0, 10)
const fromKey = (key: string) => new Date(`${key}T00:00:00Z`)

function addDays(date: Date, count: number) {
  const next = new Date(date)
  next.setUTCDate(next.getUTCDate() + count)
  return next
}

function addMonths(date: Date, count: number) {
  const next = new Date(date)
  next.setUTCDate(1)
  next.setUTCMonth(next.getUTCMonth() + count)
  const following = new Date(next)
  following.setUTCMonth(following.getUTCMonth() + 1, 0)
  next.setUTCDate(Math.min(date.getUTCDate(), following.getUTCDate()))
  return next
}

export function TaskDate({ id, value, disabled, onChange }: {
  id: string; value: string | null; disabled: boolean; onChange: (value: string | null) => void
}) {
  const anchor = useRef<HTMLButtonElement>(null)
  const calendarId = useId()
  const [open, setOpen] = useState(false)
  const [cursor, setCursor] = useState<Date>()
  const local = new Date()
  const today = `${local.getFullYear()}-${String(local.getMonth() + 1).padStart(2, '0')}-${String(local.getDate()).padStart(2, '0')}`
  const active = cursor ?? fromKey(value ?? today)
  const start = new Date(active)
  start.setUTCDate(1)
  const first = addDays(start, -((start.getUTCDay() + 6) % 7))
  const days = Array.from({ length: 42 }, (_, index) => addDays(first, index))

  useEffect(() => {
    if (!open || !cursor) return
    const frame = requestAnimationFrame(() => {
      document.getElementById(`${calendarId}-${dayKey(cursor)}`)?.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(frame)
  }, [calendarId, cursor, open])

  function dismiss(restoreFocus: boolean) {
    setOpen(false)
    if (restoreFocus) anchor.current?.focus()
  }
  function changeMonth(count: number) {
    setCursor(addMonths(active, count))
  }
  function calendarKey(event: KeyboardEvent<HTMLButtonElement>, date: Date) {
    const offset = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key]
    const weekday = (date.getUTCDay() + 6) % 7
    if (offset !== undefined) setCursor(addDays(date, offset))
    else if (event.key === 'Home') setCursor(addDays(date, -weekday))
    else if (event.key === 'End') setCursor(addDays(date, 6 - weekday))
    else if (event.key === 'PageUp' || event.key === 'PageDown') changeMonth(event.key === 'PageUp' ? -1 : 1)
    else return
    event.preventDefault()
  }

  return (
    <div className="task-date-field">
      <button ref={anchor} id={id} type="button" className="task-field-trigger" disabled={disabled}
        aria-labelledby={`${id}-label ${id}-value`} aria-expanded={open} aria-haspopup="dialog" aria-controls={calendarId}
        onClick={() => { if (!open) setCursor(fromKey(value ?? today)); setOpen(!open) }}>
        <span id={`${id}-value`}>{value ? dayFormat.format(fromKey(value)) : 'Выбрать дату'}</span><CalendarDays aria-hidden />
      </button>
      {value && <button type="button" className="icon-button clear-date" disabled={disabled} aria-label="Очистить срок"
        title="Очистить срок" onClick={() => { onChange(null); dismiss(true) }}><X aria-hidden /></button>}
      <FloatingPanel anchor={anchor} open={open && !disabled} onDismiss={dismiss} id={calendarId}
        role="dialog" aria-label="Календарь" className="task-calendar">
        <div className="calendar-heading">
          <button type="button" className="icon-button" aria-label="Предыдущий месяц"
            onClick={() => changeMonth(-1)}><ChevronLeft aria-hidden /></button>
          <span aria-live="polite">{monthFormat.format(active)}</span>
          <button type="button" className="icon-button" aria-label="Следующий месяц"
            onClick={() => changeMonth(1)}><ChevronRight aria-hidden /></button>
        </div>
        <div role="grid" aria-label={monthFormat.format(active)}>
          <div className="calendar-row" role="row">
            {weeks.map((day) => <span key={day} role="columnheader">{day}</span>)}
          </div>
          {Array.from({ length: 6 }, (_, row) => (
            <div className="calendar-row" role="row" key={row}>
              {days.slice(row * 7, row * 7 + 7).map((day) => {
                const key = dayKey(day)
                return <span role="gridcell" aria-selected={key === value} key={key}>
                  <button type="button" id={`${calendarId}-${key}`} tabIndex={key === dayKey(active) ? 0 : -1}
                    aria-label={dayFormat.format(day)} aria-current={key === today ? 'date' : undefined}
                    data-outside={day.getUTCMonth() !== active.getUTCMonth()}
                    onClick={() => { onChange(key); dismiss(true) }}
                    onKeyDown={(event) => calendarKey(event, day)}>{day.getUTCDate()}</button>
                </span>
              })}
            </div>
          ))}
        </div>
      </FloatingPanel>
    </div>
  )
}
