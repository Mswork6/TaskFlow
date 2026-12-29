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
  cards: BoardCard[]
}

export type Priority = 'low' | 'medium' | 'high'

export interface Task {
  id: string
  title: string
  description: string | null
  priority: Priority | null
  due_date: string | null
  assignee_id: string | null
  assignee: User | null
  created_by: string | null
  is_inbox: boolean
  created_at: string
  updated_at: string
}

export interface Placement {
  id: string
  task_id: string
  board_id: string
  column_id: string
  position: number
}

export interface BoardCard extends Placement {
  task: Task
}

export interface TaskDetail extends Task {
  placements: Placement[]
  is_author?: boolean
}

export interface TaskSearchResult {
  items: TaskDetail[]
  has_more: boolean
}

export type TaskChanges = Partial<Pick<Task, 'title' | 'description' | 'priority' | 'due_date'>> &
  ({ assignee_id: string | null; board_id: string } | { assignee_id?: never; board_id?: never })

export interface BoardDetail extends BoardSummary {
  columns: BoardColumn[]
}

export interface BoardMembers {
  owner: User
  members: User[]
}
