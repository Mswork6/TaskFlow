import type { BoardSummary } from '../types/api'
import { request } from './client'

export const listBoards = (signal: AbortSignal) => request<BoardSummary[]>('/boards', { signal })
