import { closestCenter, DndContext, DragOverlay, KeyboardSensor, PointerSensor, pointerWithin,
  useDroppable, useSensor, useSensors, type CollisionDetection, type DragEndEvent,
  type KeyboardCoordinateGetter } from '@dnd-kit/core'
import { horizontalListSortingStrategy, SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { GripVertical, Plus } from 'lucide-react'
import { useState } from 'react'
import { taskError } from '../api/tasks'
import type { BoardCard, BoardColumn } from '../types/api'
import { ActionMenu } from './ActionMenu'
import { NameForm } from './Dialogs'
import { TaskCard, type CardActions } from './TaskCard'

interface ColumnActions {
  rename: (column: BoardColumn) => void
  remove: (column: BoardColumn) => void
  move: (column: BoardColumn, position: number) => void
}

const collisionDetection: CollisionDetection = (args) => {
  const kind = args.active.data.current?.kind
  const targets = args.droppableContainers.filter(({ data }) => kind === 'column'
    ? data.current?.kind === 'column'
    : data.current?.kind === 'card' || data.current?.kind === 'lane')
  if (kind === 'column') return closestCenter({ ...args, droppableContainers: targets })
  const cards = targets.filter(({ data }) => data.current?.kind === 'card')
  if (args.pointerCoordinates) {
    const hits = pointerWithin({ ...args, droppableContainers: cards })
    return hits.length ? hits : pointerWithin({ ...args, droppableContainers: targets.filter(({ data }) => data.current?.kind === 'lane') })
  }
  return closestCenter({ ...args, droppableContainers: targets.filter(({ data }) =>
    data.current?.kind === 'card' || data.current?.empty) })
}

const keyboardCoordinates: KeyboardCoordinateGetter = (event, { context }) => {
  const { active, collisionRect, droppableContainers, droppableRects } = context
  if (!active || !collisionRect || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.code)) return
  const horizontal = event.code === 'ArrowLeft' || event.code === 'ArrowRight'
  const direction = event.code === 'ArrowLeft' || event.code === 'ArrowUp' ? -1 : 1
  const kind = active.data.current?.kind
  if (kind === 'column' && !horizontal) return
  event.preventDefault()
  if (kind === 'column') {
    const index = context.over?.data.current?.index ?? active.data.current?.index
    const next = droppableContainers.getEnabled().find(({ data }) =>
      data.current?.kind === 'column' && data.current.index === index + direction)
    const rect = next && droppableRects.get(next.id)
    return rect ? { x: rect.left, y: rect.top } : undefined
  }
  const from = context.over?.data.current?.columnId ?? active.data.current?.columnId
  const candidates = droppableContainers.getEnabled().filter(({ id, data }) => {
    const rect = droppableRects.get(id)
    if (!rect || id === context.over?.id) return false
    const target = data.current
    if (target?.kind !== 'card' && !(horizontal && target?.empty)) return false
    if (horizontal ? target?.columnId === from : target?.columnId !== from) return false
    const distance = horizontal
      ? rect.left + rect.width / 2 - (collisionRect.left + collisionRect.width / 2)
      : rect.top + rect.height / 2 - (collisionRect.top + collisionRect.height / 2)
    return distance * direction > 2
  })
  const first = closestCenter({ active, collisionRect, droppableRects, droppableContainers: candidates, pointerCoordinates: null })[0]
  const rect = first && droppableRects.get(first.id)
  return rect ? { x: rect.left + (rect.width - collisionRect.width) / 2, y: rect.top + (rect.height - collisionRect.height) / 2 } : undefined
}

function SortableColumn({ column, index, total, disabled, actions, shared, cardActions }: {
  column: BoardColumn; index: number; total: number; disabled: boolean; actions: ColumnActions
  shared: boolean; cardActions: CardActions
}) {
  const [addingTask, setAddingTask] = useState(false)
  const sortable = useSortable({ id: column.id, disabled, data: { kind: 'column', columnId: column.id, index } })
  const lane = useDroppable({ id: `lane-${column.id}`, disabled,
    data: { kind: 'lane', columnId: column.id, empty: column.cards.length === 0 } })
  const sortingColumns = sortable.active?.data.current?.kind === 'column'
  return (
    <section ref={sortable.setNodeRef} className="board-column" aria-label={column.name}
      data-dragging={sortable.isDragging} data-drop-target={(sortable.isOver && !sortable.isDragging) || lane.isOver}
      style={sortingColumns ? { transform: CSS.Translate.toString(sortable.transform), transition: sortable.transition } : undefined}>
      <div className="column-header">
        <button className="icon-button drag-handle" ref={sortable.setActivatorNodeRef}
          {...sortable.attributes} {...sortable.listeners}
          aria-label={`Переместить колонку «${column.name}»`} title="Переместить колонку"
          aria-disabled={disabled}>
          <GripVertical />
        </button>
        <h2 title={column.name}>{column.name}</h2>
        <span className="column-count" aria-label={`Карточек: ${column.cards.length}`}>{column.cards.length}</span>
        <ActionMenu label={`Действия колонки «${column.name}»`} disabled={disabled} actions={[
          { label: 'Переименовать', run: () => actions.rename(column) },
          { label: 'Переместить влево', disabled: index === 0, run: () => actions.move(column, index - 1) },
          { label: 'Переместить вправо', disabled: index === total - 1, run: () => actions.move(column, index + 1) },
          { label: 'Удалить колонку', danger: true, run: () => actions.remove(column) },
        ]} />
      </div>
      <div ref={lane.setNodeRef} className="column-card-area" aria-label={`Карточки колонки «${column.name}»`}>
        <SortableContext items={column.cards.map(({ id }) => id)} strategy={verticalListSortingStrategy}>
          <ul className="column-cards">
            {column.cards.map((card) => <TaskCard key={card.id} card={card} shared={shared} disabled={disabled} actions={cardActions} />)}
          </ul>
        </SortableContext>
      </div>
      <div className="column-task-add" onKeyDown={(event) => {
        if (event.key === 'Escape' && !disabled && addingTask) setAddingTask(false)
      }}>
        {addingTask ? (
          <NameForm action="создать задачу" submitLabel="Добавить" onClose={() => setAddingTask(false)} resetOnSave
            describeError={(error) => taskError(error, 'создать задачу')}
            onSave={(title) => cardActions.create(column.id, title)} />
        ) : <button type="button" className="button add-task-button" disabled={disabled}
          onClick={() => setAddingTask(true)}><Plus />Добавить задачу</button>}
      </div>
    </section>
  )
}

export function BoardColumns({ columns, busy, actions, create, shared, cardActions }: {
  columns: BoardColumn[]; busy: boolean; actions: ColumnActions; create: (name: string) => Promise<void>
  shared: boolean; cardActions: CardActions
}) {
  const [adding, setAdding] = useState(false)
  const [draggingCard, setDraggingCard] = useState<BoardCard>()
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: keyboardCoordinates }),
  )
  const findCard = (id: string | number) => columns.flatMap(({ cards }) => cards).find((card) => card.id === id)
  function finishDrag({ active, over }: DragEndEvent) {
    setDraggingCard(undefined)
    if (busy || !over || active.id === over.id) return
    if (active.data.current?.kind === 'column') {
      const column = columns.find((item) => item.id === active.id)
      const position = columns.findIndex((item) => item.id === over.id)
      if (column && position >= 0) actions.move(column, position)
      return
    }
    const card = findCard(active.id)
    const target = columns.find((item) => item.id === over.data.current?.columnId)
    if (!card || !target) return
    const sameColumn = card.column_id === target.id
    const targetIndex = target.cards.findIndex(({ id }) => id === over.id)
    let position = targetIndex >= 0 ? targetIndex : target.cards.length - Number(sameColumn)
    const dragged = active.rect.current.translated
    if (!sameColumn && targetIndex >= 0 && dragged &&
      dragged.top + dragged.height / 2 > over.rect.top + over.rect.height / 2) position += 1
    if (!sameColumn || position !== card.position) cardActions.drop(card, target.id, position)
  }
  const add = (
    <div className="column-add">
      {adding ? (
        <div className="surface p-3" onKeyDown={(event) => { if (event.key === 'Escape' && !busy) setAdding(false) }}>
          <NameForm action="создать колонку" submitLabel="Добавить" onClose={() => setAdding(false)}
            onSave={async (name) => { await create(name); setAdding(false) }} />
        </div>
      ) : <button className="button button-secondary" disabled={busy} onClick={() => setAdding(true)}>
        <Plus />Добавить колонку
      </button>}
    </div>
  )
  if (!columns.length) return <div className="board-empty"><p>На доске пока нет колонок.</p>{add}</div>
  return (
    <div className="column-scroll" tabIndex={0} role="region" aria-label="Колонки доски">
      <DndContext sensors={sensors} collisionDetection={collisionDetection} onDragEnd={finishDrag}
        onDragStart={({ active }) => { if (active.data.current?.kind === 'card') setDraggingCard(findCard(active.id)) }}
        onDragCancel={() => setDraggingCard(undefined)} accessibility={{
        screenReaderInstructions: { draggable: 'Пробел — захват и сброс. Стрелки меняют положение. Escape отменяет перенос.' },
        announcements: {
          onDragStart: ({ active }) => active.data.current?.kind === 'column' ? 'Колонка захвачена.' : 'Карточка захвачена.',
          onDragOver: ({ over }) => over ? 'Выбрана позиция.' : undefined,
          onDragEnd: ({ over }) => over ? 'Перенос завершён.' : 'Перенос отменён.',
          onDragCancel: () => 'Перенос отменён.',
        },
      }}>
        <SortableContext items={columns.map((column) => column.id)} strategy={horizontalListSortingStrategy}>
          {columns.map((column, index) => <SortableColumn key={column.id} column={column}
            index={index} total={columns.length} disabled={busy} actions={actions} shared={shared} cardActions={cardActions} />)}
        </SortableContext>
        <DragOverlay dropAnimation={null}>{draggingCard && <div className="task-drag-preview">{draggingCard.task.title}</div>}</DragOverlay>
      </DndContext>
      {add}
    </div>
  )
}
