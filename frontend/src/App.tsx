import { Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { errorMessage } from './api/client'
import { AppShell } from './components/AppShell'
import { useSession } from './hooks/session'
import { AuthPage } from './pages/AuthPage'
import { BoardPage } from './pages/BoardPage'
import { InboxPage } from './pages/InboxPage'
import { SettingsPage } from './pages/WorkspacePages'

function ProtectedRoutes() {
  const { user } = useSession()
  return user ? <AppShell key={user.id} user={user} /> : <Navigate to="/login" replace />
}

function GuestRoutes() {
  const { user } = useSession()
  return user ? <Navigate to="/inbox" replace /> : <Outlet />
}

export function App() {
  const { user, error, retry } = useSession()
  if (user === undefined) {
    return (
      <main className="auth-layout">
        {error ? (
          <section className="surface auth-card" aria-labelledby="session-error">
            <h1 id="session-error">Не удалось проверить сессию</h1>
            <p className="error-notice" role="alert">{errorMessage(error)}</p>
            <button className="button button-secondary" onClick={retry}>Повторить</button>
          </section>
        ) : <p role="status">Проверяем сессию…</p>}
      </main>
    )
  }
  return (
    <Routes>
      <Route element={<GuestRoutes />}>
        <Route path="/login" element={<AuthPage key="login" />} />
        <Route path="/register" element={<AuthPage key="register" registration />} />
      </Route>
      <Route element={<ProtectedRoutes />}>
        <Route path="/inbox" element={<InboxPage />} />
        <Route path="/boards/:id" element={<BoardPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to={user ? '/inbox' : '/login'} replace />} />
    </Routes>
  )
}
