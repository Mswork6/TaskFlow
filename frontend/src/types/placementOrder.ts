import type { BoardColumn, Placement } from './api'

export function projectPlacement(columns: BoardColumn[], placement: Placement): BoardColumn[] {
  const source = columns.find((column) => column.cards.some(({ id }) => id === placement.id))
  const card = source?.cards.find(({ id }) => id === placement.id)
  const destination = columns.find(({ id }) => id === placement.column_id)
  if (!source || !card || !destination) return columns
  const target = destination.cards.filter(({ id }) => id !== placement.id)
  if (placement.position < 0 || placement.position > target.length) return columns
  target.splice(placement.position, 0, { ...card, ...placement })
  return columns.map((column) => {
    if (column.id !== source.id && column.id !== destination.id) return column
    const cards = column.id === destination.id ? target : column.cards.filter(({ id }) => id !== placement.id)
    return { ...column, cards: cards.map((item, position) => ({ ...item, position })) }
  })
}
