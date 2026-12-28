import { Inbox, LayoutGrid, Menu, Settings, Users, X } from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { useBoards } from '../hooks/boards'
import type { BoardSummary, User } from '../types/api'

interface BoardGroupProps {
  title: string
  boards: BoardSummary[]
  type: BoardSummary['type']
}

function BoardGroup({ title, boards, type }: BoardGroupProps) {
  const Icon = type === 'personal' ? LayoutGrid : Users
  return (
    <div className="nav-group">
      <h2>{title}</h2>
      {boards.filter((board) => board.type === type).map((board) => (
        <NavLink className="nav-entry" key={board.id} to={`/boards/${board.id}`} title={board.name}>
          <Icon /><span>{board.name}</span>
        </NavLink>
      ))}
    </div>
  )
}

interface SidebarProps {
  email: string
  boards: BoardSummary[]
  pending: boolean
  error: Error | null
  retry: () => void
  mobile?: boolean
}

function Sidebar({ email, boards, pending, error, retry, mobile }: SidebarProps) {
  return (
    <nav className="sidebar" aria-label={mobile ? 'Мобильная навигация' : 'Основная навигация'}>
      <div className="sidebar-scroll">
        <NavLink className="nav-entry" to="/inbox"><Inbox /><span>Входящие</span></NavLink>
        <BoardGroup title="Личные доски" boards={boards} type="personal" />
        <BoardGroup title="Общие доски" boards={boards} type="shared" />
        {pending && <p className="sidebar-status" role="status">Загружаем доски…</p>}
        {error && (
          <div className="sidebar-status">
            <p role="alert">{errorMessage(error)}</p>
            <button className="text-button" onClick={retry}>Повторить</button>
          </div>
        )}
      </div>
      <div className="sidebar-footer">
        <NavLink className="nav-entry" to="/settings"><Settings /><span>Настройки аккаунта</span></NavLink>
        <p className="sidebar-email" title={email}>{email}</p>
      </div>
    </nav>
  )
}

export type WorkspaceContext = { boards: ReturnType<typeof useBoards>; menu: ReactNode }

export function AppShell({ user }: { user: User }) {
  const boards = useBoards(user.id)
  const sidebar = { email: user.email, boards: boards.isError ? [] : (boards.data ?? []),
    pending: boards.isPending, error: boards.error, retry: () => { void boards.refetch() } }
  const drawer = useRef<HTMLDialogElement>(null)
  const { pathname } = useLocation()

  useEffect(() => { drawer.current?.close() }, [pathname])
  useEffect(() => {
    const desktop = matchMedia('(min-width: 768px)')
    const onResize = () => { if (desktop.matches) drawer.current?.close() }
    desktop.addEventListener('change', onResize)
    return () => desktop.removeEventListener('change', onResize)
  }, [])

  const menu = (
    <button className="icon-button mobile-menu" aria-label="Открыть меню" title="Открыть меню"
      onClick={() => drawer.current?.showModal()}><Menu /></button>
  )
  return (
    <div className="app-shell">
      <aside className="desktop-sidebar"><Sidebar {...sidebar} /></aside>
      <dialog ref={drawer} className="navigation-drawer" aria-label="Навигация"
        onClick={(event) => { if (event.target === event.currentTarget) drawer.current?.close() }}>
        <div className="drawer-body" onClick={(event) => {
          if (event.target instanceof Element && event.target.closest('a')) drawer.current?.close()
        }}>
          <div className="drawer-header">
            <button className="icon-button" aria-label="Закрыть меню" title="Закрыть меню"
              onClick={() => drawer.current?.close()}><X /></button>
          </div>
          <Sidebar {...sidebar} mobile />
        </div>
      </dialog>
      <main className="workspace"><Outlet context={{ boards, menu } satisfies WorkspaceContext} /></main>
    </div>
  )
}
