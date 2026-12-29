import type { BoardColumn } from './api'

export function projectColumn(columns: BoardColumn[], id: string, position: number): BoardColumn[] {
  const index = columns.findIndex((column) => column.id === id)
  if (index < 0 || index === position || position < 0 || position >= columns.length) return columns
  const ordered = [...columns]
  const [column] = ordered.splice(index, 1)
  ordered.splice(position, 0, column)
  return ordered.map((item, index) => item.position === index ? item : { ...item, position: index })
}
