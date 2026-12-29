import { Users } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Navigate, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import * as api from '../api/boards'
import { ActionMenu } from '../components/ActionMenu'
import type { WorkspaceContext } from '../components/AppShell'
import { BoardColumns } from '../components/BoardColumns'
import { ConfirmDialog, Dialog, DialogNotice, NameForm } from '../components/Dialogs'
import { MembersDialog } from '../components/MembersDialog'
import { useBoard, useBoardListCache, useBoardOperation } from '../hooks/boards'
import type { BoardColumn, BoardDetail } from '../types/api'
import { WorkspacePage } from './WorkspacePages'

const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i

type Selection =
  | { kind: 'members' | 'rename-board' | 'delete-board' | 'leave' }
  | { kind: 'rename-column' | 'delete-column'; column: BoardColumn }

export function BoardPage() {
  const { id } = useParams()
  const { userId } = useOutletContext<WorkspaceContext>()
  if (!id || !uuid.test(id)) return <Navigate to="/inbox" replace state={{ unavailable: true }} />
  return <BoardRoute key={id} id={id.toLowerCase()} userId={userId} />
}

function BoardRoute({ id, userId }: { id: string; userId: string }) {
  const query = useBoard(userId, id)
  if (query.isPending || (query.data === null && query.isFetching)) {
    return <WorkspacePage title="Доска"><p role="status">Загружаем доску…</p></WorkspacePage>
  }
  if (query.isError && !query.data) return (
    <WorkspacePage title="Доска">
      <p className="error-notice" role="alert">{api.boardError(query.error, 'загрузить доску')}</p>
      <button className="button button-secondary mt-3" onClick={() => { void query.refetch() }}>Повторить</button>
    </WorkspacePage>
  )
  if (!query.data) return <Navigate to="/inbox" replace state={{ unavailable: true }} />
  return <BoardWorkspace board={query.data} userId={userId} refreshNotice={query.isError && (
    <div className="error-notice" role="alert">
      <p>{api.boardError(query.error, 'обновить доску')} Показаны последние загруженные данные.</p>
      <button className="text-button" type="button" disabled={query.isFetching}
        onClick={() => { void query.refetch() }}>{query.isFetching ? 'Обновляем…' : 'Повторить загрузку'}</button>
    </div>
  )} />
}

function BoardWorkspace({ board, userId, refreshNotice }: { board: BoardDetail; userId: string; refreshNotice: ReactNode }) {
  const [selection, setSelection] = useState<Selection | null>(null)
  const [moving, setMoving] = useState(false)
  const [moveError, setMoveError] = useState('')
  const operation = useBoardOperation(userId, board.id)
  const list = useBoardListCache(userId)
  const navigate = useNavigate()
  const close = () => setSelection(null)
  const owner = board.role === 'owner'
  const membersLabel = board.type === 'shared' ? 'Участники' : 'Пригласить участника'
  const busy = operation.pending || moving
  const columns = [...board.columns].sort((first, second) => first.position - second.position)

  async function move(column: BoardColumn, position: number) {
    if (busy || column.position === position) return
    setMoving(true)
    setMoveError('')
    try {
      await operation.run(() => api.updateColumn(column.id, { position }))
      await operation.refresh()
    } catch (error) {
      setMoveError(api.boardError(error, 'переместить колонку'))
    } finally {
      setMoving(false)
    }
  }

  const controls = (
    <>
      <button className="button button-secondary board-members-button" disabled={busy} aria-label={membersLabel} title={membersLabel}
        onClick={() => setSelection({ kind: 'members' })}><Users />
        <span>{membersLabel}</span>
      </button>
      <ActionMenu label="Действия доски" disabled={busy} actions={owner ? [
        { label: 'Переименовать доску', run: () => setSelection({ kind: 'rename-board' }) },
        { label: 'Удалить доску', danger: true, run: () => setSelection({ kind: 'delete-board' }) },
      ] : [{ label: 'Покинуть доску', danger: true, run: () => setSelection({ kind: 'leave' }) }]} />
    </>
  )
  const workspace = (
    <WorkspacePage title={board.name} actions={controls} board>
      {!selection && refreshNotice && <div className="board-feedback">{refreshNotice}</div>}
      {moveError && <p className="error-notice board-feedback" role="alert">{moveError}</p>}
      {moving && <p className="board-feedback text-secondary-text" role="status">Сохраняем порядок колонок…</p>}
      <BoardColumns columns={columns} busy={busy} actions={{
        move: (column, position) => { void move(column, position) },
        rename: (column) => setSelection({ kind: 'rename-column', column }),
        remove: (column) => setSelection({ kind: 'delete-column', column }),
      }} create={async (name) => {
        await operation.run(() => api.createColumn(board.id, name))
        await operation.refresh()
      }} />
      {selection?.kind === 'members' && <MembersDialog board={board} userId={userId} onClose={close} />}
      {selection?.kind === 'rename-board' && owner && (
        <Dialog title="Переименовать доску" onClose={close} busy={busy}>
          <NameForm initial={board.name} action="переименовать доску" submitLabel="Сохранить" onClose={close}
            onSave={async (name) => {
              const renamed = await operation.run(() => api.renameBoard(board.id, name))
              list.update(renamed)
              await operation.refresh()
              close()
            }} />
        </Dialog>
      )}
      {selection?.kind === 'delete-board' && owner && (
        <ConfirmDialog title="Удалить доску?" label="Удалить доску" action="удалить доску" onClose={close} busy={busy}
          description={<p>Доска «{board.name}», её колонки и карточки будут удалены. Задачи без оставшихся размещений будут удалены полностью.</p>}
          onConfirm={async () => {
            await operation.run(() => api.deleteBoard(board.id))
            navigate('/inbox', { replace: true })
            operation.remove()
          }} />
      )}
      {selection?.kind === 'leave' && !owner && (
        <ConfirmDialog title="Покинуть доску?" label="Покинуть доску" action="покинуть доску" onClose={close} busy={busy}
          description={<p>Вы потеряете доступ к доске «{board.name}». Снова пригласить вас сможет владелец.</p>}
          onConfirm={async () => {
            await operation.run(() => api.removeMember(board.id, userId))
            navigate('/inbox', { replace: true })
            operation.remove()
          }} />
      )}
      {selection?.kind === 'rename-column' && (
        <Dialog title="Переименовать колонку" onClose={close} busy={busy}>
          <NameForm initial={selection.column.name} action="переименовать колонку" submitLabel="Сохранить" onClose={close}
            onSave={async (name) => {
              await operation.run(() => api.updateColumn(selection.column.id, { name }))
              await operation.refresh()
              close()
            }} />
        </Dialog>
      )}
      {selection?.kind === 'delete-column' && (
        <ConfirmDialog title="Удалить колонку?" label="Удалить колонку" action="удалить колонку" onClose={close} busy={busy}
          description={<p>Колонка «{selection.column.name}» и карточки в ней будут удалены с этой доски. Задачи без оставшихся размещений будут удалены полностью.</p>}
          onConfirm={async () => {
            await operation.run(() => api.deleteColumn(selection.column.id))
            await operation.refresh()
            close()
          }} />
      )}
    </WorkspacePage>
  )
  return <DialogNotice.Provider value={refreshNotice && <div className="mb-3">{refreshNotice}</div>}>
    {workspace}
  </DialogNotice.Provider>
}
