import { Inbox, LayoutGrid, Menu, Plus, Settings, Users, X } from 'lucide-react'
import { createContext, useContext, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { useBoards } from '../hooks/boards'
import { RealtimeContext, useRealtime, type RealtimeStatus } from '../hooks/realtime'
import type { BoardSummary, User } from '../types/api'
import { CreateBoardDialog } from './CreateBoardDialog'

export interface InboxPanelContextValue {
  /** Portal target inside the panel body; rendered only when the panel can open. */
  slot: HTMLDivElement | null
  open: boolean
  close: () => void
}

export const InboxPanelContext = createContext<InboxPanelContextValue>({ slot: null, open: false, close: () => undefined })

export function useInboxPanel() {
  return useContext(InboxPanelContext)
}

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
  create: () => void
  inbox: { open: boolean; toggle: () => void; atInbox: boolean }
  inboxToggleRef?: RefObject<HTMLButtonElement | null>
  mobile?: boolean
}

function Sidebar({ email, boards, pending, error, retry, create, inbox, inboxToggleRef, mobile }: SidebarProps) {
  return (
    <nav className="sidebar" aria-label={mobile ? 'Мобильная навигация' : 'Основная навигация'}>
      <div className="sidebar-scroll">
        {mobile || inbox.atInbox
          ? <NavLink className="nav-entry" to="/inbox"><Inbox /><span>Входящие</span></NavLink>
          : <button type="button" ref={inboxToggleRef} className="nav-entry" data-active={inbox.open} aria-expanded={inbox.open}
            aria-controls="inbox-panel" onClick={inbox.toggle}>
            <Inbox /><span>Входящие</span>
          </button>}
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
        <button className="nav-entry w-full" onClick={create}><Plus /><span>Создать доску</span></button>
        <NavLink className="nav-entry" to="/settings"><Settings /><span>Настройки аккаунта</span></NavLink>
        <p className="sidebar-email" title={email}>{email}</p>
      </div>
    </nav>
  )
}

export type WorkspaceContext = { userId: string; menu: ReactNode }

export function AppShell({ user }: { user: User }) {
  const realtime: RealtimeStatus = useRealtime(user.id)
  const boards = useBoards(user.id)
  const drawer = useRef<HTMLDialogElement>(null)
  const inboxToggle = useRef<HTMLButtonElement>(null)
  const [creating, setCreating] = useState(false)
  const [inboxOpen, setInboxOpen] = useState(false)
  const [inboxSlot, setInboxSlot] = useState<HTMLDivElement | null>(null)
  const { pathname } = useLocation()
  const closeInbox = () => setInboxOpen(false)
  const toggleInbox = () => setInboxOpen((open) => !open)
  const sidebar = { email: user.email, boards: boards.data ?? [],
    pending: boards.isPending, error: boards.error, retry: () => { void boards.refetch() },
    create: () => { drawer.current?.close(); setCreating(true) },
    inbox: { open: inboxOpen, toggle: toggleInbox, atInbox: pathname === '/inbox' },
    inboxToggleRef: inboxToggle,
  }

  useEffect(() => { drawer.current?.close() }, [pathname])
  useEffect(() => {
    const desktop = matchMedia('(min-width: 768px)')
    const onResize = () => { if (desktop.matches) drawer.current?.close(); else closeInbox() }
    desktop.addEventListener('change', onResize)
    return () => desktop.removeEventListener('change', onResize)
  }, [])
  useEffect(() => {
    if (!inboxOpen) return
    const close = document.querySelector<HTMLElement>('#inbox-panel .inbox-panel-close')
    close?.focus({ preventScroll: true })
  }, [inboxOpen])

  const menu = (
    <button className="icon-button mobile-menu" aria-label="Открыть меню" title="Открыть меню"
      onClick={() => drawer.current?.showModal()}><Menu /></button>
  )
  return (
    <InboxPanelContext.Provider value={{ slot: inboxSlot, open: inboxOpen, close: closeInbox }}>
    <RealtimeContext.Provider value={realtime}>
    <div className="app-shell">
      <aside className="desktop-sidebar">
        <Sidebar {...sidebar} />
      </aside>
      <aside id="inbox-panel" className="inbox-panel" data-open={inboxOpen} aria-hidden={!inboxOpen} inert={!inboxOpen}
        aria-label="Входящие" onKeyDown={(event) => { if (event.key === 'Escape') closeInbox() }}>
        <div className="inbox-panel-inner">
          <div className="inbox-panel-header">
            <h2>Входящие</h2>
            <button type="button" className="icon-button inbox-panel-close" aria-label="Закрыть панель входящих"
              title="Закрыть панель" onClick={() => { closeInbox(); inboxToggle.current?.focus() }}><X /></button>
          </div>
          <div ref={setInboxSlot} className="inbox-panel-body" />
        </div>
      </aside>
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
      <main className="workspace"><Outlet context={{ userId: user.id, menu } satisfies WorkspaceContext} /></main>
      {creating && <CreateBoardDialog userId={user.id} boards={boards} onClose={() => setCreating(false)} />}
    </div>
    </RealtimeContext.Provider>
    </InboxPanelContext.Provider>
  )
}
