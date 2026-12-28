import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import * as auth from '../api/auth'
import { ApiError } from '../api/client'
import type { Credentials, User } from '../types/api'

const sessionKey = ['session'] as const
export const accountKey = ['account'] as const
const expiredMessage = 'Сессия истекла. Войдите снова.'

interface SessionState {
  user: User | null | undefined
  error: Error | null
  notice: string
  retry: () => void
  signIn: (credentials: Credentials) => Promise<void>
  signOut: () => Promise<void>
  expire: (userId: string) => void
  isCurrent: () => boolean
}

const SessionContext = createContext<SessionState | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const channel = useRef<BroadcastChannel | null>(null)
  const version = useRef(0)
  const currentVersion = version.current
  const [notice, setNotice] = useState('')

  function clearAccountData() {
    version.current += 1
    client.removeQueries({ queryKey: accountKey })
    client.getMutationCache().clear()
  }

  const session = useQuery({
    queryKey: sessionKey,
    queryFn: async ({ signal }) => {
      const previous = client.getQueryData<User | null>(sessionKey)
      let user: User | null
      try {
        user = await auth.getSession(signal)
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 401) throw error
        user = null
      }
      signal.throwIfAborted()
      if (previous && previous.id !== user?.id) {
        clearAccountData()
        setNotice(user ? '' : expiredMessage)
      }
      return user
    },
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  })

  useEffect(() => {
    if (typeof BroadcastChannel === 'undefined') return
    const broadcast = new BroadcastChannel('taskflow-session')
    channel.current = broadcast
    broadcast.onmessage = ({ data }) => {
      if (data !== 'login' && data !== 'logout') return
      version.current += 1
      client.removeQueries({ queryKey: accountKey })
      client.getMutationCache().clear()
      setNotice('')
      void client.resetQueries({ queryKey: sessionKey })
    }
    return () => {
      channel.current = null
      broadcast.close()
    }
  }, [client])

  async function signIn(credentials: Credentials) {
    const user = await auth.login(credentials)
    await client.cancelQueries({ queryKey: sessionKey })
    clearAccountData()
    setNotice('')
    client.setQueryData(sessionKey, user)
    channel.current?.postMessage('login')
  }

  async function signOut() {
    try {
      await auth.logout()
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) throw error
    }
    await client.cancelQueries({ queryKey: sessionKey })
    clearAccountData()
    setNotice('')
    client.setQueryData(sessionKey, null)
    channel.current?.postMessage('logout')
  }

  function expire(userId: string) {
    if (client.getQueryData<User | null>(sessionKey)?.id !== userId) return
    void client.cancelQueries({ queryKey: sessionKey })
    clearAccountData()
    setNotice(expiredMessage)
    client.setQueryData(sessionKey, null)
  }

  return (
    <SessionContext.Provider value={{
      user: session.data, error: session.error, notice, signIn, signOut, expire,
      isCurrent: () => currentVersion === version.current,
      retry: () => { void session.refetch() },
    }}>
      {children}
    </SessionContext.Provider>
  )
}

export function useSession() {
  const session = useContext(SessionContext)
  if (!session) throw new Error('Missing session provider')
  return session
}
