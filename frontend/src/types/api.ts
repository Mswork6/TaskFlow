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
