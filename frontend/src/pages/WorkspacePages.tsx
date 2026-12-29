import { LogOut } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useOutletContext } from 'react-router-dom'
import { errorMessage } from '../api/client'
import type { WorkspaceContext } from '../components/AppShell'
import { useRealtimeStatus } from '../hooks/realtime'
import { useSession } from '../hooks/session'
import { TransitionNotice } from '../components/TransitionNotice'

export function WorkspacePage({ title, children, actions, board = false }: {
  title: string; children?: ReactNode; actions?: ReactNode; board?: boolean
}) {
  const { menu } = useOutletContext<WorkspaceContext>()
  const realtime = useRealtimeStatus()
  return (
    <>
      <header className="workspace-header">
        {menu}
        <h1 title={title}>{title}</h1>
        <TransitionNotice className="ws-status" message={
          realtime === 'connecting' ? 'Подключение к обновлениям…'
            : realtime === 'reconnecting' ? 'Связь с обновлениями потеряна' : ''
        } />
        {actions && <div className="workspace-actions">{actions}</div>}
      </header>
      <div className={board ? 'board-content' : 'workspace-content'}>{children}</div>
    </>
  )
}

export function SettingsPage() {
  const { user, signOut } = useSession()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function logout() {
    if (pending) return
    setPending(true)
    setError('')
    try {
      await signOut()
    } catch (failure) {
      setError(errorMessage(failure))
    } finally {
      setPending(false)
    }
  }

  return (
    <WorkspacePage title="Настройки аккаунта">
      <section className="surface account-card" aria-label="Текущий аккаунт">
        <dl><dt>Email</dt><dd>{user?.email}</dd></dl>
        {error && <p className="error-notice" role="alert">{error}</p>}
        <div><button className="button button-secondary" onClick={() => { void logout() }} disabled={pending}>
          <LogOut />{pending ? 'Выход…' : 'Выйти из аккаунта'}
        </button></div>
      </section>
      <p className="placeholder">Здесь будут настройки персонального API-токена.</p>
    </WorkspacePage>
  )
}
