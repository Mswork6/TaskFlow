export interface User {
  id: string
  email: string
}

export interface Credentials {
  email: string
  password: string
}

export interface BoardSummary {
  id: string
  name: string
  type: 'personal' | 'shared'
  owner_id: string
  role: 'owner' | 'member'
  created_at: string
}

export interface Column {
  id: string
  board_id: string
  name: string
  position: number
}

export interface BoardColumn extends Column {
  cards: { id: string; task: { title: string } }[]
}

export interface BoardDetail extends BoardSummary {
  columns: BoardColumn[]
}

export interface BoardMembers {
  owner: User
  members: User[]
}
