import { closestCenter, DndContext, DragOverlay, KeyboardSensor, PointerSensor, pointerWithin,
  useDroppable, useSensor, useSensors, type CollisionDetection, type DragCancelEvent, type DragEndEvent, type DragMoveEvent,
  type KeyboardCoordinateGetter } from '@dnd-kit/core'
import { horizontalListSortingStrategy, SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { GripVertical, Plus } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { taskError } from '../api/tasks'
import type { BoardCard, BoardColumn, Placement } from '../types/api'
import { projectPlacement } from '../types/placementOrder'
import { ActionMenu } from './ActionMenu'
import { NameForm } from './Dialogs'
import { TaskCard, TaskDragPreview, type CardActions } from './TaskCard'

interface ColumnActions {
  rename: (column: BoardColumn) => void
  remove: (column: BoardColumn) => void
  move: (column: BoardColumn, position: number) => void
}

const motionDuration = 210
const motionEase = 'cubic-bezier(.2,.65,.35,1)'
const cardGap = 8
const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches
type Slot = { columnId: string; position: number }
type CardDrag = { card: BoardCard; height: number; slot: Slot }

const collisionDetection: CollisionDetection = (args) => {
  const kind = args.active.data.current?.kind
  const targets = args.droppableContainers.filter(({ data }) => kind === 'column'
    ? data.current?.kind === 'column'
    : data.current?.kind === 'card' || data.current?.kind === 'lane')
  if (kind === 'column') return closestCenter({ ...args, droppableContainers: targets })
  const pointer = args.pointerCoordinates
  if (pointer) {
    const lanes = targets.filter(({ data }) => data.current?.kind === 'lane')
    const hits = pointerWithin({ ...args, droppableContainers: lanes })
    const lane = lanes.find(({ id }) => id === hits[0]?.id)
    const columnId = lane?.data.current?.columnId
    if (!lane || !columnId) return []
    // Measure the untransformed layout. Moving neighbours must not change the hit zones.
    const cards = targets.filter(({ id, data }) =>
      id !== args.active.id && data.current?.kind === 'card' && data.current?.columnId === columnId)
    const position = cards.filter(({ id }) => {
      const rect = args.droppableRects.get(id)
      return rect && pointer.y >= rect.top + rect.height / 2 - 2
    }).length
    return [{ id: lane.id, data: { slot: { columnId, position } satisfies Slot } }]
  }
  return closestCenter({ ...args, droppableContainers: targets.filter(({ data }) =>
    data.current?.kind === 'card' || data.current?.empty) })
}

function cardShift(columnId: string, index: number, drag?: CardDrag) {
  if (!drag) return 0
  const { card, height, slot } = drag
  const distance = height + cardGap
  if (card.column_id === slot.columnId) {
    if (columnId !== slot.columnId) return 0
    if (index > card.position && index <= slot.position) return -distance
    if (index < card.position && index >= slot.position) return distance
  } else {
    if (columnId === card.column_id && index > card.position) return -distance
    if (columnId === slot.columnId && index >= slot.position) return distance
  }
  return 0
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

function SortableColumn({ column, index, total, disabled, actions, shared, cardActions, drag }: {
  column: BoardColumn; index: number; total: number; disabled: boolean; actions: ColumnActions
  shared: boolean; cardActions: CardActions; drag?: CardDrag
}) {
  const [addingTask, setAddingTask] = useState(false)
  const [keepForm, setKeepForm] = useState(false)
  useEffect(() => {
    if (addingTask) { setKeepForm(true); return }
    const timer = window.setTimeout(() => setKeepForm(false), reducedMotion() ? 0 : 160)
    return () => window.clearTimeout(timer)
  }, [addingTask])
  const sortable = useSortable({ id: column.id, disabled, data: { kind: 'column', columnId: column.id, index } })
  const lane = useDroppable({ id: `lane-${column.id}`, disabled,
    data: { kind: 'lane', columnId: column.id, empty: column.cards.length === 0 } })
  const sortingColumns = sortable.active?.data.current?.kind === 'column'
  const target = drag?.slot.columnId === column.id
  const room = target && drag.card.column_id !== column.id ? drag.height + cardGap : 0
  return (
    <section ref={sortable.setNodeRef} className="board-column" aria-label={column.name}
      data-dragging={sortable.isDragging} data-drop-target={(sortable.isOver && !sortable.isDragging) || target}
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
      <div ref={lane.setNodeRef} className="column-card-area" aria-label={`Карточки колонки «${column.name}»`}
        style={room ? { paddingBottom: room + 8 } : undefined}>
        <SortableContext items={column.cards.map(({ id }) => id)} strategy={verticalListSortingStrategy}>
          <ul className="column-cards" data-projecting={Boolean(drag)}>
            {column.cards.map((card, position) => <TaskCard key={card.id} card={card} shared={shared}
              disabled={disabled} actions={cardActions} shift={cardShift(column.id, position, drag)} />)}
          </ul>
        </SortableContext>
      </div>
      <div className="column-task-add" onKeyDown={(event) => {
        if (event.key === 'Escape' && !disabled && addingTask) setAddingTask(false)
      }}>
        <div className="inline-reveal" data-expanded={addingTask} inert={!addingTask}>
          <div>{(addingTask || keepForm) && <NameForm action="создать задачу" submitLabel="Добавить"
            onClose={() => setAddingTask(false)} resetOnSave describeError={(error) => taskError(error, 'создать задачу')}
            onSave={(title) => cardActions.create(column.id, title)} />}</div>
        </div>
        <div className="inline-reveal" data-expanded={!addingTask} inert={addingTask}>
          <div><button type="button" className="button add-task-button" disabled={disabled}
            onClick={() => setAddingTask(true)}><Plus />Добавить задачу</button></div>
        </div>
      </div>
    </section>
  )
}

export function BoardColumns({ columns, busy, actions, create, shared, cardActions }: {
  columns: BoardColumn[]; busy: boolean; actions: ColumnActions; create: (name: string) => Promise<void>
  shared: boolean; cardActions: CardActions
}) {
  const [adding, setAdding] = useState(false)
  const [drag, setDrag] = useState<CardDrag>()
  const [pendingDrop, setPendingDrop] = useState<Placement>()
  const [landing, setLanding] = useState<{ card: BoardCard; rect: { top: number; left: number; width: number }; finish?: () => void }>()
  const landingNode = useRef<HTMLDivElement>(null)
  const board = useRef<HTMLDivElement>(null)
  const firstRects = useRef<Map<string, DOMRect> | undefined>(undefined)
  const visualColumns = pendingDrop ? projectPlacement(columns, pendingDrop) : columns
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: keyboardCoordinates }),
  )
  const findCard = (id: string | number) => columns.flatMap(({ cards }) => cards).find((card) => card.id === id)
  function rememberPositions(except?: string) {
    if (reducedMotion()) return
    firstRects.current = new Map()
    board.current?.querySelectorAll<HTMLElement>('[data-placement-id]').forEach((element) => {
      const id = element.dataset.placementId
      if (id && id !== except) firstRects.current?.set(id, element.getBoundingClientRect())
    })
  }
  useLayoutEffect(() => {
    const previous = firstRects.current
    firstRects.current = undefined
    if (!previous) return
    board.current?.querySelectorAll<HTMLElement>('[data-placement-id]').forEach((element) => {
      const old = previous.get(element.dataset.placementId ?? '')
      if (!old) return
      for (const animation of element.getAnimations()) animation.cancel()
      const rect = element.getBoundingClientRect()
      const x = old.x - rect.x
      const y = old.y - rect.y
      if (Math.abs(x) < 1 && Math.abs(y) < 1) return
      element.animate([{ transform: `translate(${x}px,${y}px)` }, { transform: 'none' }],
        { duration: motionDuration, easing: motionEase })
    })
  })
  useLayoutEffect(() => {
    if (!landing) return
    const preview = landingNode.current
    const target = board.current?.querySelector<HTMLElement>(`[data-placement-id="${landing.card.id}"]`)
    if (!preview || !target) { landing.finish?.(); setLanding(undefined); return }
    const rect = target.getBoundingClientRect()
    target.style.visibility = 'hidden'
    const animation = preview.animate([
      { transform: 'none' },
      { transform: `translate(${rect.left - landing.rect.left}px,${rect.top - landing.rect.top}px)` },
    ], { duration: motionDuration, easing: motionEase, fill: 'forwards' })
    animation.onfinish = () => {
      setLanding(undefined)
      landing.finish?.()
    }
    return () => {
      animation.cancel()
      target.style.visibility = ''
    }
  }, [landing])

  function slotAt(event: DragMoveEvent, card: BoardCard): Slot | undefined {
    const pointerSlot = event.collisions?.[0]?.data?.slot as Slot | undefined
    if (pointerSlot) return pointerSlot
    const target = columns.find(({ id }) => id === event.over?.data.current?.columnId)
    if (!target) return
    const index = target.cards.findIndex(({ id }) => id === event.over?.id)
    return { columnId: target.id, position: index < 0 ? target.cards.length - Number(card.column_id === target.id) : index }
  }

  function showSlot(event: DragMoveEvent) {
    setDrag((current) => {
      if (!current) return current
      const slot = slotAt(event, current.card) ?? { columnId: current.card.column_id, position: current.card.position }
      return current.slot.columnId === slot.columnId && current.slot.position === slot.position ? current : { ...current, slot }
    })
  }

  function cancelDrag(event?: DragCancelEvent | DragEndEvent) {
    rememberPositions(drag?.card.id)
    const rect = event?.active.rect.current.translated
    if (drag && rect && !reducedMotion()) setLanding({ card: drag.card, rect })
    setDrag(undefined)
  }

  function commitDrag(event: DragEndEvent) {
    if (event.active.data.current?.kind === 'column') {
      if (busy || !event.over || event.active.id === event.over.id) return
      const column = columns.find(({ id }) => id === event.active.id)
      const position = columns.findIndex(({ id }) => id === event.over?.id)
      if (column && position >= 0) actions.move(column, position)
      return
    }
    const card = findCard(event.active.id)
    const slot = card && slotAt(event, card)
    if (busy || pendingDrop || !card || !slot || (card.column_id === slot.columnId && card.position === slot.position)) {
      cancelDrag(event)
      return
    }
    rememberPositions(card.id)
    const rect = event.active.rect.current.translated
    const arrived = rect && !reducedMotion()
      ? new Promise<void>((finish) => setLanding({ card, rect, finish }))
      : Promise.resolve()
    setPendingDrop({ id: card.id, task_id: card.task_id, board_id: card.board_id,
      column_id: slot.columnId, position: slot.position })
    setDrag(undefined)
    // Keep the visual order until both the landing animation and the authoritative response are settled.
    void Promise.allSettled([arrived, cardActions.drop(card, slot.columnId, slot.position)]).then(() => {
      rememberPositions()
      setPendingDrop(undefined)
    })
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
    <div ref={board} className="column-scroll" tabIndex={0} role="region" aria-label="Колонки доски">
      <DndContext sensors={sensors} collisionDetection={collisionDetection} onDragEnd={commitDrag}
        onDragStart={({ active }) => {
          setLanding(undefined)
          if (active.data.current?.kind !== 'card') return
          const card = findCard(active.id)
          if (card) setDrag({ card, height: active.rect.current.initial?.height ??
            board.current?.querySelector(`[data-placement-id="${card.id}"]`)?.getBoundingClientRect().height ?? 0,
            slot: { columnId: card.column_id, position: card.position } })
        }}
        onDragMove={showSlot} onDragOver={showSlot} onDragCancel={cancelDrag} accessibility={{
        screenReaderInstructions: { draggable: 'Пробел — захват и сброс. Стрелки меняют положение. Escape отменяет перенос.' },
        announcements: {
          onDragStart: ({ active }) => active.data.current?.kind === 'column' ? 'Колонка захвачена.' : 'Карточка захвачена.',
          onDragOver: ({ over }) => over ? 'Выбрана позиция.' : undefined,
          onDragEnd: ({ over }) => over ? 'Перенос завершён.' : 'Перенос отменён.',
          onDragCancel: () => 'Перенос отменён.',
        },
      }}>
        <SortableContext items={columns.map((column) => column.id)} strategy={horizontalListSortingStrategy}>
          {visualColumns.map((column, index) => <SortableColumn key={column.id} column={column}
            index={index} total={columns.length} disabled={busy || Boolean(pendingDrop)}
            actions={actions} shared={shared} cardActions={cardActions} drag={drag} />)}
        </SortableContext>
        <DragOverlay dropAnimation={null} style={{ pointerEvents: 'none' }}>
          {drag && <TaskDragPreview card={drag.card} shared={shared} />}
        </DragOverlay>
      </DndContext>
      {landing && createPortal(
        <div ref={landingNode} className="pointer-events-none fixed z-40"
          style={{ top: landing.rect.top, left: landing.rect.left, width: landing.rect.width }}>
          <TaskDragPreview card={landing.card} shared={shared} />
        </div>, document.body)}
      {add}
    </div>
  )
}
