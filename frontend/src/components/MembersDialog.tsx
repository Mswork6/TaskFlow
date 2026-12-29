import { useId, useState, type FormEvent } from 'react'
import { boardError, inviteMember, removeMember } from '../api/boards'
import { ApiError } from '../api/client'
import { useBoardListCache, useBoardOperation, useMembers } from '../hooks/boards'
import type { BoardDetail, User } from '../types/api'
import { Confirmation, Dialog } from './Dialogs'

export function MembersDialog({ board, userId, onClose }: { board: BoardDetail; userId: string; onClose: () => void }) {
  const owner = board.role === 'owner'
  const operation = useBoardOperation(userId, board.id)
  const list = useBoardListCache(userId)
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [confirmation, setConfirmation] = useState<{ email: string } | { member: User } | null>(null)
  const emailId = useId()

  async function invite(address: string, confirm: boolean) {
    const user = await operation.run(() => inviteMember(board.id, address, confirm))
    if (confirm) list.refresh()
    setConfirmation(null)
    setEmail('')
    setStatus(`${user.email} получил доступ к доске.`)
    await operation.refresh()
    await operation.refreshRelated()
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (operation.pending) return
    setError('')
    setStatus('')
    try {
      await invite(email.trim(), false)
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'make_shared_confirmation_required') {
        setConfirmation({ email: email.trim() })
      } else {
        setError(boardError(failure, 'пригласить участника'))
      }
    }
  }

  function selectRemoval(member: User) {
    setStatus('')
    setError('')
    setConfirmation({ member })
  }

  if (confirmation && 'email' in confirmation) {
    return (
      <Dialog key="share" title="Сделать доску общей?" onClose={() => setConfirmation(null)} busy={operation.pending}>
        <Confirmation label="Сделать общей и пригласить" action="пригласить участника" danger={false}
          description={<p>Доска «{board.name}» станет общей. Пользователь {confirmation.email} получит доступ к её задачам и колонкам.</p>}
          onConfirm={() => invite(confirmation.email, true)} onClose={() => setConfirmation(null)} />
      </Dialog>
    )
  }
  if (confirmation && 'member' in confirmation) {
    const member = confirmation.member
    return (
      <Dialog key="remove" title="Исключить участника?" onClose={() => setConfirmation(null)} busy={operation.pending}>
        <Confirmation label="Исключить" action="исключить участника"
          description={<p>У пользователя {member.email} больше не будет доступа к доске «{board.name}».</p>}
          onClose={() => setConfirmation(null)} onConfirm={async () => {
            await operation.run(() => removeMember(board.id, member.id))
            await operation.refresh()
            await operation.refreshRelated()
            setStatus(`Участник ${member.email} исключён.`)
            setConfirmation(null)
          }} />
      </Dialog>
    )
  }
  return (
    <Dialog key="members" title={board.type === 'shared' ? 'Участники' : 'Пригласить участника'}
      onClose={onClose} busy={operation.pending}>
      <div className="form-stack">
        <p className="text-secondary-text wrap-anywhere">{board.name}</p>
        {board.type === 'shared' && <MemberList boardId={board.id} userId={userId}
          remove={owner ? selectRemoval : undefined} />}
        {owner && (
          <form className="form-stack" onSubmit={submit}>
            <div className="field">
              <label htmlFor={emailId}>Email участника</label>
              <input id={emailId} type="email" required value={email} disabled={operation.pending}
                onChange={(event) => setEmail(event.target.value)} />
            </div>
            {error && <p className="error-notice" role="alert">{error}</p>}
            <div className="dialog-actions">
              <button className="button button-primary" disabled={operation.pending}>
                {operation.pending ? 'Приглашаем…' : 'Пригласить'}
              </button>
            </div>
          </form>
        )}
        {status && <p className="success wrap-anywhere" role="status">{status}</p>}
      </div>
    </Dialog>
  )
}

function MemberList({ userId, boardId, remove }: { userId: string; boardId: string; remove?: (member: User) => void }) {
  const members = useMembers(userId, boardId)
  if (members.isPending) return <p role="status">Загружаем участников…</p>
  if (members.isError) return (
    <div>
      <p className="error-notice" role="alert">{boardError(members.error, 'загрузить участников')}</p>
      <button className="text-button" onClick={() => { void members.refetch() }}>Повторить</button>
    </div>
  )
  if (!members.data) return null
  return (
    <ul className="member-list" aria-label="Состав доски">
      <li><div><span>{members.data.owner.email}</span><small>Владелец</small></div></li>
      {members.data.members.map((member) => (
        <li key={member.id}>
          <div><span>{member.email}</span><small>Участник</small></div>
          {remove && <button className="button button-secondary danger-text" onClick={() => remove(member)}
            aria-label={`Исключить ${member.email}`}>Исключить</button>}
        </li>
      ))}
    </ul>
  )
}
