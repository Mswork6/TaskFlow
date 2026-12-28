import { LogOut } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Navigate, useLocation, useOutletContext, useParams } from 'react-router-dom'
import { errorMessage } from '../api/client'
import type { WorkspaceContext } from '../components/AppShell'
import { useSession } from '../hooks/session'

function WorkspacePage({ title, children }: { title: string; children?: ReactNode }) {
  const { menu } = useOutletContext<WorkspaceContext>()
  return (
    <>
      <header className="workspace-header">
        {menu}
        <h1 title={title}>{title}</h1>
      </header>
      <div className="workspace-content">{children}</div>
    </>
  )
}

export function InboxPage() {
  const { state } = useLocation()
  return (
    <WorkspacePage title="Входящие">
      {state?.unavailable && <p className="inline-notice" role="status">Доска больше недоступна.</p>}
      <p className="placeholder">Здесь будут личные задачи.</p>
    </WorkspacePage>
  )
}

export function BoardPage() {
  const { id } = useParams()
  const { boards } = useOutletContext<WorkspaceContext>()
  if (boards.isPending) return <WorkspacePage title="Доска"><p role="status">Загружаем доску…</p></WorkspacePage>
  if (boards.isError) {
    return (
      <WorkspacePage title="Доска">
        <p className="error-notice" role="alert">{errorMessage(boards.error)}</p>
        <button className="button button-secondary mt-3" onClick={() => { void boards.refetch() }}>Повторить</button>
      </WorkspacePage>
    )
  }
  const board = boards.data.find((item) => item.id === id)
  if (!board) return <Navigate to="/inbox" replace state={{ unavailable: true }} />
  return <WorkspacePage title={board.name}><p className="placeholder">Здесь будут колонки и карточки доски.</p></WorkspacePage>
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
