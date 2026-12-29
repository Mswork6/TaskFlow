import { useSortable } from '@dnd-kit/sortable'
import { AlignLeft, CalendarDays, Ellipsis, GripVertical, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'
import type { BoardCard } from '../types/api'
import { ActionMenu } from './ActionMenu'
import { priorityLabels } from './TaskDetails'

export interface CardActions {
  create: (columnId: string, title: string) => Promise<void>
  open: (card: BoardCard) => void
  move: (card: BoardCard) => void
  drop: (card: BoardCard, columnId: string, position: number) => Promise<void>
  remove: (card: BoardCard) => void
}

function shortDate(value: string) {
  const date = new Date(`${value}T00:00:00Z`)
  return new Intl.DateTimeFormat('ru', {
    day: 'numeric', month: 'short', timeZone: 'UTC',
    year: date.getUTCFullYear() === new Date().getFullYear() ? undefined : 'numeric',
  }).format(date)
}

function CardContents({ card, shared, controls }: {
  card: BoardCard; shared: boolean; controls?: { grip: ReactNode; title: ReactNode; menu: ReactNode }
}) {
  const task = card.task
  const hasDescription = Boolean(task.description?.trim())
  const assignee = shared ? task.assignee?.email : undefined
  return (
    <>
      <div className="task-card-head">
        {controls?.grip ?? <span className="icon-button"><GripVertical /></span>}
        {controls?.title ?? <span className="task-title">{task.title}</span>}
        {controls?.menu ?? <span className="icon-button"><Ellipsis /></span>}
      </div>
      {(hasDescription || task.priority || task.due_date || assignee) && (
        <div className="task-card-meta">
          {hasDescription && <span title="Есть описание" aria-label="Есть описание"><AlignLeft aria-hidden /></span>}
          {task.priority && <span className={`priority-${task.priority}`}>{priorityLabels[task.priority]}</span>}
          {task.due_date && <span title={`Срок: ${task.due_date}`}>
            <CalendarDays aria-hidden /><time dateTime={task.due_date}>{shortDate(task.due_date)}</time>
          </span>}
          {assignee && <span className="task-assignee" title={assignee} aria-label={`Исполнитель: ${assignee}`}>
            <UserRound aria-hidden /><span>{assignee}</span>
          </span>}
        </div>
      )}
    </>
  )
}

export function TaskDragPreview({ card, shared }: { card: BoardCard; shared: boolean }) {
  return <div className="task-card task-drag-preview" aria-hidden><CardContents card={card} shared={shared} /></div>
}

export function TaskCard({ card, shared, disabled, actions, shift }: {
  card: BoardCard; shared: boolean; disabled: boolean; actions: CardActions; shift: number
}) {
  const { task } = card
  const sortable = useSortable({ id: card.id, data: { kind: 'card', columnId: card.column_id }, disabled, transition: null })
  return (
    <li ref={sortable.setNodeRef} className="task-card" data-placement-id={card.id} data-dragging={sortable.isDragging}
      style={shift ? { transform: `translateY(${shift}px)` } : undefined}>
      <CardContents card={card} shared={shared} controls={{
        grip: <button type="button" ref={sortable.setActivatorNodeRef} {...sortable.attributes} {...sortable.listeners}
          className="icon-button drag-handle" aria-disabled={disabled}
          aria-label={`Перетащить карточку «${task.title}»`} title="Перетащить карточку"><GripVertical /></button>,
        title: <button type="button" className="task-title" onClick={() => actions.open(card)}>{task.title}</button>,
        menu: <ActionMenu label={`Действия карточки «${task.title}»`} disabled={disabled} actions={[
          { label: 'Переместить карточку', run: () => actions.move(card) },
          { label: 'Удалить карточку с доски', run: () => actions.remove(card), danger: true },
        ]} />,
      }} />
    </li>
  )
}
