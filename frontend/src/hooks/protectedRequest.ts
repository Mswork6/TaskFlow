import { ApiError } from '../api/client'
import { useSession } from './session'

export function useProtectedRequest() {
  const { user, expire, isCurrent } = useSession()
  const userId = user?.id
  return async function authorized<T>(operation: () => Promise<T>, signal?: AbortSignal): Promise<T> {
    if (!userId || !isCurrent()) throw new DOMException('Session changed', 'AbortError')
    try {
      signal?.throwIfAborted()
      const result = await operation()
      signal?.throwIfAborted()
      if (!isCurrent()) throw new DOMException('Session changed', 'AbortError')
      return result
    } catch (error) {
      if (!signal?.aborted && isCurrent() && error instanceof ApiError && error.status === 401) expire(userId)
      throw error
    }
  }
}
