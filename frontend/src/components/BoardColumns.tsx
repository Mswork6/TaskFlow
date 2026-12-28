import { closestCenter, DndContext, KeyboardSensor, PointerSensor, useSensor, useSensors } from '@dnd-kit/core'
import { horizontalListSortingStrategy, SortableContext, sortableKeyboardCoordinates, useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { GripVertical, Plus } from 'lucide-react'
import { useState } from 'react'
import type { BoardColumn } from '../types/api'
import { ActionMenu } from './ActionMenu'
import { NameForm } from './Dialogs'

interface ColumnActions {
  rename: (column: BoardColumn) => void
  remove: (column: BoardColumn) => void
  move: (column: BoardColumn, position: number) => void
}

function SortableColumn({ column, index, total, disabled, actions }: {
  column: BoardColumn; index: number; total: number; disabled: boolean; actions: ColumnActions
}) {
  const sortable = useSortable({ id: column.id, disabled })
  return (
    <section ref={sortable.setNodeRef} className="board-column" aria-label={column.name}
      data-dragging={sortable.isDragging} data-drop-target={sortable.isOver && !sortable.isDragging}
      style={{ transform: CSS.Translate.toString(sortable.transform), transition: sortable.transition }}>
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
      {column.cards.length > 0 && (
        <ul className="column-cards">
          {column.cards.map((card) => <li className="card-preview" key={card.id}>{card.task.title}</li>)}
        </ul>
      )}
    </section>
  )
}

export function BoardColumns({ columns, busy, actions, create }: {
  columns: BoardColumn[]; busy: boolean; actions: ColumnActions; create: (name: string) => Promise<void>
}) {
  const [adding, setAdding] = useState(false)
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )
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
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={({ active, over }) => {
        if (busy || !over || active.id === over.id) return
        const column = columns.find((item) => item.id === active.id)
        const position = columns.findIndex((item) => item.id === over.id)
        if (column && position >= 0) actions.move(column, position)
      }} accessibility={{
        screenReaderInstructions: { draggable: 'Пробел — захват и сброс. Стрелки меняют положение. Escape отменяет перенос.' },
        announcements: {
          onDragStart: () => 'Колонка захвачена.',
          onDragOver: ({ over }) => over ? 'Позиция колонки изменена.' : undefined,
          onDragEnd: ({ over }) => over ? 'Перенос завершён.' : 'Перенос отменён.',
          onDragCancel: () => 'Перенос отменён.',
        },
      }}>
        <SortableContext items={columns.map((column) => column.id)} strategy={horizontalListSortingStrategy}>
          {columns.map((column, index) => <SortableColumn key={column.id} column={column}
            index={index} total={columns.length} disabled={busy} actions={actions} />)}
        </SortableContext>
      </DndContext>
      {add}
    </div>
  )
}
