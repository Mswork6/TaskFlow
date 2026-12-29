import type { BoardCard, BoardColumn, Placement } from './api'

// Places the card into its destination column. When the source placement is not
// on the board (for example an incoming task placed by drag), only inserts it.
export function projectPlacement(columns: BoardColumn[], placement: Placement, card?: BoardCard): BoardColumn[] {
  const source = columns.find((column) => column.cards.some(({ id }) => id === placement.id))
  const found = source?.cards.find(({ id }) => id === placement.id)
  const destination = columns.find(({ id }) => id === placement.column_id)
  if (!destination) return columns
  const moving = found ?? card
  if (!moving) return columns
  const target = destination.cards.filter(({ id }) => id !== placement.id)
  if (placement.position < 0 || placement.position > target.length) return columns
  target.splice(placement.position, 0, { ...moving, ...placement })
  return columns.map((column) => {
    if (column.id !== source?.id && column.id !== destination.id) return column
    const cards = column.id === destination.id ? target : column.cards.filter(({ id }) => id !== placement.id)
    return { ...column, cards: cards.map((item, position) => ({ ...item, position })) }
  })
}
