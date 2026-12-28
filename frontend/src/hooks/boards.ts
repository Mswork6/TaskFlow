import { useQuery } from '@tanstack/react-query'
import { listBoards } from '../api/boards'
import { ApiError } from '../api/client'
import { accountKey, useSession } from './session'

export function useBoards(userId: string) {
  const { expire } = useSession()
  return useQuery({
    queryKey: [...accountKey, userId, 'boards'],
    queryFn: async ({ signal }) => {
      try {
        return await listBoards(signal)
      } catch (error) {
        if (!signal.aborted && error instanceof ApiError && error.status === 401) expire(userId)
        throw error
      }
    },
  })
}
