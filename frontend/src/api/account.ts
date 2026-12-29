import { request } from './client'

export interface TokenState {
  active: boolean
  created_at: string | null
}

export interface IssuedToken {
  active: boolean
  created_at: string
  token: string
}

export const getTokenState = (signal: AbortSignal) => request<TokenState>('/account/api-token', { signal })
export const issueToken = () => request<IssuedToken>('/account/api-token', { method: 'POST' })
export const rotateToken = () => request<IssuedToken>('/account/api-token/rotate', { method: 'POST' })
export const revokeToken = () => request<void>('/account/api-token', { method: 'DELETE' })
