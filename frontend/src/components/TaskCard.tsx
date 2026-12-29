import { useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { AlignLeft, CalendarDays, GripVertical, UserRound } from 'lucide-react'
import type { BoardCard } from '../types/api'
import { ActionMenu } from './ActionMenu'
import { priorityLabels } from './TaskDetails'

export interface CardActions {
  create: (columnId: string, title: string) => Promise<void>
  open: (card: BoardCard) => void
  move: (card: BoardCard) => void
  drop: (card: BoardCard, columnId: string, position: number) => void
  remove: (card: BoardCard) => void
}

function shortDate(value: string) {
  const date = new Date(`${value}T00:00:00Z`)
  return new Intl.DateTimeFormat('ru', {
    day: 'numeric', month: 'short', timeZone: 'UTC',
    year: date.getUTCFullYear() === new Date().getFullYear() ? undefined : 'numeric',
  }).format(date)
}

export function TaskCard({ card, shared, disabled, actions }: {
  card: BoardCard; shared: boolean; disabled: boolean; actions: CardActions
}) {
  const task = card.task
  const hasDescription = Boolean(task.description?.trim())
  const sortable = useSortable({ id: card.id, data: { kind: 'card', columnId: card.column_id }, disabled })
  const assignee = shared ? task.assignee?.email : undefined
  const sortingCards = sortable.active?.data.current?.kind === 'card'
  return (
    <li ref={sortable.setNodeRef} className="task-card" data-drop-target={sortingCards && sortable.isOver && !sortable.isDragging}
      data-dragging={sortable.isDragging}
      style={sortingCards ? { transform: CSS.Translate.toString(sortable.transform), transition: sortable.transition } : undefined}>
      <div className="task-card-head">
        <button type="button" ref={sortable.setActivatorNodeRef} {...sortable.attributes} {...sortable.listeners}
          className="icon-button drag-handle" aria-disabled={disabled}
          aria-label={`Перетащить карточку «${task.title}»`} title="Перетащить карточку"><GripVertical /></button>
        <button type="button" className="task-title" onClick={() => actions.open(card)}>{task.title}</button>
        <ActionMenu label={`Действия карточки «${task.title}»`} disabled={disabled} inScroll actions={[
          { label: 'Переместить карточку', run: () => actions.move(card) },
          { label: 'Удалить карточку с доски', run: () => actions.remove(card), danger: true },
        ]} />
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
    </li>
  )
}
