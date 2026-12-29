import { Users } from 'lucide-react'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Navigate, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import * as api from '../api/boards'
import * as tasks from '../api/tasks'
import { ActionMenu } from '../components/ActionMenu'
import { useInboxPanel, type WorkspaceContext } from '../components/AppShell'
import { BoardColumns } from '../components/BoardColumns'
import { BoardTaskDetails, DeleteCardDialog, MoveCardDialog } from '../components/BoardTaskDialogs'
import { ConfirmDialog, Dialog, DialogNotice, NameForm } from '../components/Dialogs'
import { InboxSection } from '../components/InboxSection'
import { MembersDialog } from '../components/MembersDialog'
import { TransitionNotice } from '../components/TransitionNotice'
import { useBoard, useBoardListCache, useBoardOperation, useBoards } from '../hooks/boards'
import { useBoardPlacements, useTaskData } from '../hooks/taskData'
import type { BoardCard, BoardColumn, BoardDetail, TaskDetail } from '../types/api'
import { WorkspacePage } from './WorkspacePages'

const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i

type Selection =
  | { kind: 'members' | 'rename-board' | 'delete-board' | 'leave' }
  | { kind: 'rename-column' | 'delete-column'; column: BoardColumn }
  | { kind: 'task'; placementId: string; showPlacements?: boolean }
  | { kind: 'move-card' | 'delete-card'; placementId: string }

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
  const [moving, setMoving] = useState<'column' | 'card' | null>(null)
  const [moveError, setMoveError] = useState('')
  const operation = useBoardOperation(userId, board.id)
  const taskData = useTaskData(userId)
  const inbox = useInboxPanel()
  const list = useBoardListCache(userId)
  const navigate = useNavigate()
  const close = useCallback(() => setSelection(null), [])
  const owner = board.role === 'owner'
  const membersLabel = board.type === 'shared' ? 'Участники' : 'Пригласить участника'
  const busy = operation.pending || moving !== null
  const columns = [...board.columns].sort((first, second) => first.position - second.position)
  const boardList = useBoards(userId)
  const placements = useBoardPlacements(userId, board.id, columns.some(({ cards }) => cards.length > 0))
  const visibleBoards = new Set(boardList.data?.map(({ id }) => id))
  const placementCounts = Object.fromEntries(Object.entries(placements.data ?? {}).map(([id, placements]) =>
    [id, placements.filter((boardId) => boardId === board.id || visibleBoards.has(boardId)).length]))
  const placementId = selection && 'placementId' in selection ? selection.placementId : null
  const card = placementId ? columns.flatMap((column) => column.cards).find(({ id }) => id === placementId) : undefined
  useEffect(() => {
    if (placementId && !card) close()
  }, [placementId, card, close])

  async function move(column: BoardColumn, position: number) {
    if (busy || column.position === position) return
    setMoving('column')
    setMoveError('')
    try {
      const updated = await operation.run(() => api.updateColumn(column.id, { position }))
      operation.applyColumn(updated)
      await operation.refresh()
    } catch (error) {
      setMoveError(api.boardError(error, 'переместить колонку'))
      void operation.refresh()
    } finally {
      setMoving(null)
    }
  }

  async function moveCard(placement: BoardCard, columnId: string, position: number) {
    setMoving('card')
    setMoveError('')
    try {
      const moved = await operation.run(() => tasks.movePlacement(placement.id, columnId, position))
      taskData.applyPlacement(moved)
      await operation.refreshRelated(board.id)
    } catch (error) {
      await operation.refreshRelated(board.id)
      throw error
    } finally {
      setMoving(null)
    }
  }

  // Places an inbox task dropped onto a board column, replacing the optimistic
  // projection with the authoritative placement.
  async function placeInbox(task: TaskDetail, columnId: string, position: number) {
    const placed = await operation.run(() => tasks.addPlacement(task.id, board.id, columnId, position))
    taskData.updateInbox(task, true)
    taskData.applyPlacement(placed, { ...placed, task })
    await operation.refreshRelated(board.id)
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
      <TransitionNotice className="board-progress surface" error={Boolean(moveError)}
        message={moveError || (moving === 'column' ? 'Сохраняем порядок колонок…'
          : moving === 'card' ? 'Сохраняем положение карточки…' : '')} />
      <BoardColumns columns={columns} busy={busy} placementCounts={placementCounts}
        inbox={inbox.slot ? { element: inbox.slot, content: <InboxSection />, drop: placeInbox } : undefined} actions={{
        move,
        rename: (column) => setSelection({ kind: 'rename-column', column }),
        remove: (column) => setSelection({ kind: 'delete-column', column }),
      }} shared={board.type === 'shared'} cardActions={{
        create: async (columnId, title) => {
          await operation.run(() => tasks.createTask(title, board.id, columnId))
          await operation.refreshRelated(board.id)
        },
        open: (placement, showPlacements) => setSelection({ kind: 'task', placementId: placement.id, showPlacements }),
        move: (placement) => setSelection({ kind: 'move-card', placementId: placement.id }),
        remove: (placement) => setSelection({ kind: 'delete-card', placementId: placement.id }),
        drop: (placement, columnId, position) => moveCard(placement, columnId, position)
          .catch((error) => setMoveError(tasks.taskError(error, 'переместить карточку'))),
      }} create={async (name) => {
        await operation.run(() => api.createColumn(board.id, name))
        await operation.refresh()
      }} />
      {card && selection?.kind === 'task' &&
        <BoardTaskDetails key={card.id} board={board} card={card} userId={userId} onClose={close} showPlacements={selection.showPlacements} />}
      {card && selection?.kind === 'move-card' && (
        <MoveCardDialog card={card} columns={columns} onClose={close}
          onMove={(columnId, position) => moveCard(card, columnId, position)} />
      )}
      {card && selection?.kind === 'delete-card' && (
        <DeleteCardDialog card={card} busy={busy} onClose={close} afterDelete={() => {
          close()
          void operation.refreshRelated()
        }} onDelete={async () => {
          await operation.run(() => tasks.deletePlacement(card.id))
        }} />
      )}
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
          onConfirm={() => operation.run(() => api.deleteBoard(board.id))} afterConfirm={() => {
            navigate('/inbox', { replace: true })
            operation.remove()
            void operation.refreshRelated()
          }} />
      )}
      {selection?.kind === 'leave' && !owner && (
        <ConfirmDialog title="Покинуть доску?" label="Покинуть доску" action="покинуть доску" onClose={close} busy={busy}
          description={<p>Вы потеряете доступ к доске «{board.name}». Снова пригласить вас сможет владелец.</p>}
          onConfirm={() => operation.run(() => api.removeMember(board.id, userId))} afterConfirm={() => {
            navigate('/inbox', { replace: true })
            operation.remove()
            void operation.refreshRelated()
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
          onConfirm={() => operation.run(() => api.deleteColumn(selection.column.id))} afterConfirm={() => {
            close()
            void operation.refreshRelated()
          }} />
      )}
    </WorkspacePage>
  )
  return <DialogNotice.Provider value={refreshNotice && <div className="mb-3">{refreshNotice}</div>}>
    {workspace}
  </DialogNotice.Provider>
}
