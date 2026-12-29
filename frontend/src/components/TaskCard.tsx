import { useSortable } from '@dnd-kit/sortable'
import type { DraggableAttributes } from '@dnd-kit/core'
import { AlignLeft, CalendarDays, Ellipsis, GripVertical, Layers, UserRound } from 'lucide-react'
import { memo, type ReactNode } from 'react'
import type { BoardCard, Task } from '../types/api'
import { ActionMenu } from './ActionMenu'
import { priorityLabels } from './TaskDetails'

export interface CardActions {
  create: (columnId: string, title: string) => Promise<void>
  open: (card: BoardCard, showPlacements?: boolean) => void
  move: (card: BoardCard) => void
  drop: (card: BoardCard, columnId: string, position: number) => Promise<void>
  remove: (card: BoardCard) => void
}

const dayMonth = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const dayMonthYear = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

function shortDate(value: string) {
  const date = new Date(`${value}T00:00:00Z`)
  return (date.getUTCFullYear() === new Date().getFullYear() ? dayMonth : dayMonthYear).format(date)
}

function CardContents({ task, shared, controls, placements, onPlacements }: {
  task: Task; shared: boolean; controls?: { grip?: ReactNode; title: ReactNode; menu: ReactNode }
  placements?: number; onPlacements?: () => void
}) {
  const hasDescription = Boolean(task.description?.trim())
  const assignee = shared ? task.assignee?.email : undefined
  const multiple = (placements ?? 0) > 1
  return (
    <>
      <div className="task-card-head">
        {controls ? controls.grip : <span className="icon-button"><GripVertical /></span>}
        {controls?.title ?? <span className="task-title">{task.title}</span>}
        {controls?.menu ?? <span className="icon-button"><Ellipsis /></span>}
      </div>
      <div className="task-card-meta-frame" data-show={Boolean(hasDescription || task.priority || task.due_date || assignee || multiple)}>
        <div><div className="task-card-meta">
          {hasDescription && <span title="Есть описание" aria-label="Есть описание"><AlignLeft aria-hidden /></span>}
          {task.priority && <span className={`priority-${task.priority}`}>{priorityLabels[task.priority]}</span>}
          {task.due_date && <span title={`Срок: ${task.due_date}`}>
            <CalendarDays aria-hidden /><time dateTime={task.due_date}>{shortDate(task.due_date)}</time>
          </span>}
          {assignee && <span className="task-assignee" title={assignee} aria-label={`Исполнитель: ${assignee}`}>
            <UserRound aria-hidden /><span>{assignee}</span>
          </span>}
          {onPlacements ? <button type="button" className="placement-badge" onClick={onPlacements}
            data-visible={multiple} disabled={!multiple} aria-hidden={!multiple}
            aria-label={multiple ? `Размещения задачи «${task.title}»: ${placements}` : undefined}><Layers aria-hidden />
            {multiple && <span className="placement-number" key={placements}>{placements}</span>}</button>
            : multiple && <span className="placement-badge"><Layers aria-hidden />{placements}</span>}
        </div></div>
      </div>
    </>
  )
}

export function TaskDragPreview({ card, shared, placements }: { card: BoardCard; shared: boolean; placements: number }) {
  return <div className="task-card task-drag-preview" aria-hidden><CardContents task={card.task} shared={shared} placements={placements} /></div>
}

type SortableHandle = Pick<ReturnType<typeof useSortable>, 'attributes' | 'listeners' | 'setActivatorNodeRef'>

const BoardCardContents = memo(function BoardCardContents({ card, shared, disabled, actions, placements,
  attributes, listeners, setActivatorNodeRef }: SortableHandle & {
  card: BoardCard; shared: boolean; disabled: boolean; actions: CardActions; placements: number
}) {
  const { task } = card
  return <CardContents task={task} shared={shared} placements={placements} onPlacements={() => actions.open(card, true)} controls={{
    grip: <button type="button" ref={setActivatorNodeRef} {...attributes} {...listeners}
      className="icon-button drag-handle" aria-disabled={disabled}
      aria-label={`Перетащить карточку «${task.title}»`} title="Перетащить карточку"><GripVertical /></button>,
    title: <button type="button" className="task-title" onClick={() => actions.open(card)}>{task.title}</button>,
    menu: <ActionMenu label={`Действия карточки «${task.title}»`} disabled={disabled} actions={[
      { label: 'Переместить карточку', run: () => actions.move(card) },
      { label: 'Удалить карточку с доски', run: () => actions.remove(card), danger: true },
    ]} />,
  }} />
})

export function TaskCard({ card, shared, disabled, actions, shift, placements }: {
  card: BoardCard; shared: boolean; disabled: boolean; actions: CardActions; shift: number; placements: number
}) {
  const sortable = useSortable({ id: card.id, data: { kind: 'card', columnId: card.column_id }, disabled, transition: null })
  return (
    <li ref={sortable.setNodeRef} className="task-card" data-placement-id={card.id} data-dragging={sortable.isDragging}
      style={shift ? { transform: `translateY(${shift}px)` } : undefined}>
      <BoardCardContents card={card} shared={shared} disabled={disabled} actions={actions} placements={placements}
        attributes={sortable.attributes} listeners={sortable.listeners} setActivatorNodeRef={sortable.setActivatorNodeRef} />
    </li>
  )
}

export interface InboxDragHandle {
  attributes: DraggableAttributes
  // eslint-disable-next-line @typescript-eslint/no-unsafe-function-type -- dnd-kit SyntheticListenerMap has no public type export
  listeners: Record<string, Function> | undefined
  setActivatorNodeRef: (element: HTMLElement | null) => void
}

export function InboxTaskCard({ task, onOpen, onPlace, onDelete, drag }: {
  task: Task; onOpen: () => void; onPlace: () => void; onDelete: () => void; drag?: InboxDragHandle
}) {
  return <article className="task-card">
    <CardContents task={task} shared={false} controls={{
      grip: drag?.listeners
        ? <button type="button" ref={drag.setActivatorNodeRef} {...drag.attributes} {...drag.listeners}
          className="icon-button drag-handle" aria-label={`Перетащить задачу «${task.title}» на доску`}
          title="Перетащить на доску"><GripVertical /></button>
        : <span className="icon-button"><GripVertical /></span>,
      title: <button type="button" className="task-title" onClick={onOpen}>{task.title}</button>,
      menu: <ActionMenu label={`Действия задачи «${task.title}»`} actions={[
        { label: 'Распределить на доску', run: onPlace },
        { label: 'Удалить задачу', run: onDelete, danger: true },
      ]} />,
    }} /></article>
}
