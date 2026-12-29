import { Layers, Plus } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useBoard, useBoards } from '../hooks/boards'
import type { BoardDetail, Placement, TaskDetail } from '../types/api'

function PlacementRow({ placement, userId, current, open }: {
  placement: Placement; userId: string; current: BoardDetail; open: (id: string) => void
}) {
  const here = placement.board_id === current.id
  const query = useBoard(userId, placement.board_id, !here)
  const board = here ? current : query.data
  const column = board?.columns.find(({ id }) => id === placement.column_id)
  if (!board || !column) return null
  return <li className="placement-row">
    <div>{here ? <strong>{board.name}</strong> :
      <button type="button" className="text-button" onClick={() => open(board.id)}>{board.name}</button>}
      <span className="text-secondary-text">{column.name} · {placement.position + 1}</span></div>
    {here && <span className="text-secondary-text">Текущая доска</span>}
  </li>
}

export function TaskPlacements({ task, current, userId, leave, onAdd, focusOnOpen }: {
  task: TaskDetail; current: BoardDetail; userId: string; leave: (after: () => void) => void; onAdd?: () => void; focusOnOpen?: boolean
}) {
  const boards = useBoards(userId)
  const navigate = useNavigate()
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (!focusOnOpen) return
    const frame = requestAnimationFrame(() => heading.current?.focus())
    return () => cancelAnimationFrame(frame)
  }, [focusOnOpen])
  const visible = new Set(boards.data?.map(({ id }) => id))
  const placements = task.placements.filter(({ board_id }) => board_id === current.id || visible.has(board_id))
  return <section className="task-placements" aria-label="Размещения">
    <h3 ref={heading} tabIndex={-1}><Layers aria-hidden />Размещения</h3>
    <ul>{placements.map((placement) => <PlacementRow key={placement.id} placement={placement} userId={userId}
      current={current} open={(id) => leave(() => navigate(`/boards/${id}`))} />)}</ul>
    {onAdd && <button type="button" className="button button-secondary justify-self-start" onClick={onAdd}>
      <Plus aria-hidden />Добавить на доску
    </button>}
  </section>
}
