import { request } from './client'
import type { Credentials, User } from '../types/api'

export const getSession = (signal: AbortSignal) => request<User>('/auth/me', { signal })
export const login = (body: Credentials) => request<User>('/auth/login', { method: 'POST', body })
export const register = (body: Credentials) => request<User>('/auth/register', { method: 'POST', body })
export const logout = () => request<void>('/auth/logout', { method: 'POST' })
