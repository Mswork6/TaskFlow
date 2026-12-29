import { Check, Copy, LogOut } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useOutletContext } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { getTokenState, issueToken, revokeToken, rotateToken, type IssuedToken } from '../api/account'
import type { WorkspaceContext } from '../components/AppShell'
import { ConfirmDialog, Dialog } from '../components/Dialogs'
import { TransitionNotice } from '../components/TransitionNotice'
import { accountKey, useSession } from '../hooks/session'
import { useProtectedRequest } from '../hooks/protectedRequest'
import { useRealtimeStatus } from '../hooks/realtime'

const tokenKey = (userId: string) => [...accountKey, userId, 'api-token'] as const

function tokenError(error: unknown): string {
  if (error instanceof TypeError) return 'Не удалось связаться с сервером. Проверьте подключение и попробуйте снова.'
  return errorMessage(error)
}

function formatDate(value: string | null) {
  if (!value) return ''
  return new Intl.DateTimeFormat('ru', { dateStyle: 'long', timeStyle: 'short' }).format(new Date(value))
}

export function CopyButton({ value, label, onResult }: { value: string; label?: string; onResult?: (copied: boolean) => void }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    if (copied) return
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      onResult?.(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      onResult?.(false)
    }
  }
  return <button type="button" className="button button-secondary" disabled={copied}
    onClick={() => { void copy() }} aria-label={label}>
    {copied ? <Check /> : <Copy />}{copied ? 'Скопировано' : 'Копировать'}
  </button>
}

function TokenCard({ userId }: { userId: string }) {
  const request = useProtectedRequest()
  const client = useQueryClient()
  const key = tokenKey(userId)
  const state = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => request(() => getTokenState(signal), signal),
  })
  const [issued, setIssued] = useState<{ token: string; created: string; rotated: boolean } | null>(null)
  const [confirm, setConfirm] = useState<'rotate' | 'revoke' | null>(null)
  const [pending, setPending] = useState(false)
  const [lastUnconfirmedRead, setLastUnconfirmedRead] = useState(-1)
  const [error, setError] = useState('')
  const readCount = client.getQueryState(key)?.dataUpdateCount ?? 0
  const canMutate = state.isSuccess && !state.isFetching && readCount > lastUnconfirmedRead && !pending

  async function run(action: () => Promise<IssuedToken | void>, rotated = false) {
    if (!canMutate) return
    setPending(true)
    setError('')
    try {
      const result = await request(action)
      if (result && 'token' in result) setIssued({ token: result.token, created: result.created_at, rotated })
    } catch (failure) {
      setError(tokenError(failure))
    } finally {
      // A previously cached GET cannot confirm the outcome of this mutation.
      setLastUnconfirmedRead(client.getQueryState(key)?.dataUpdateCount ?? 0)
      setPending(false)
      void state.refetch()
    }
  }

  const active = state.data?.active
  return (
    <section className="surface settings-card" aria-labelledby="token-heading">
      <h2 id="token-heading">Персональный API-токен</h2>
      {state.isPending && <p role="status">Загружаем состояние токена…</p>}
      {state.isError && <div role="alert" className="error-notice">
        <p>{tokenError(state.error)}</p>
        <button type="button" className="text-button" disabled={state.isFetching} onClick={() => { void state.refetch() }}>Повторить загрузку</button>
      </div>}
      {state.data && <p>
        {active
          ? <>Токен активен. Создан: <time dateTime={state.data.created_at ?? undefined}>{formatDate(state.data.created_at)}</time>.</>
          : 'Активный токен не создан.'}
      </p>}
      <p className="text-secondary-text">
        Токен позволяет внешним клиентам — REST API и MCP — работать с вашими досками и задачами
        в пределах актуальных прав. Хранится только хеш токена: полное значение показывается один раз.
      </p>
      <TransitionNotice className="inline-notice" error message={error} />
      <div className="dialog-actions justify-start">
        {!active && <button className="button button-primary" disabled={!canMutate}
          onClick={() => { void run(issueToken) }}>Выпустить токен</button>}
        {active && <>
          <button className="button button-secondary" disabled={!canMutate}
            onClick={() => setConfirm('rotate')}>Перевыпустить</button>
          <button className="button button-danger" disabled={!canMutate}
            onClick={() => setConfirm('revoke')}>Отозвать</button>
        </>}
      </div>
      {confirm === 'rotate' && <ConfirmDialog title="Перевыпустить токен?" label="Перевыпустить"
        action="перевыпустить токен" busy={pending} onClose={() => setConfirm(null)}
        description={<p>Действующий токен перестанет работать сразу. Замените его во всех подключённых клиентах.</p>}
        onConfirm={async () => { await run(rotateToken, true) }} afterConfirm={() => setConfirm(null)} />}
      {confirm === 'revoke' && <ConfirmDialog title="Отозвать токен?" label="Отозвать токен"
        action="отозвать токен" busy={pending} onClose={() => setConfirm(null)}
        description={<p>Все подключённые клиенты потеряют доступ до выпуска нового токена.</p>}
        onConfirm={async () => { await run(revokeToken) }} afterConfirm={() => setConfirm(null)} />}
      {issued && <TokenReveal token={issued.token} created={issued.created} rotated={issued.rotated}
        onClose={() => setIssued(null)} />}
    </section>
  )
}

// The full value exists only in this component's state. Closing it is final:
// the server keeps just the hash, so the value cannot be shown again.
function TokenReveal({ token, created, rotated, onClose }: {
  token: string; created: string; rotated: boolean; onClose: () => void
}) {
  const [copyFailed, setCopyFailed] = useState(false)
  const title = rotated ? 'Токен перевыпущен' : 'Токен создан'
  return <Dialog title={title} onClose={onClose}>
    <div className="form-stack">
      <p className="inline-notice">
        {rotated ? 'Прежний токен уже недействителен. ' : ''}
        Скопируйте токен сейчас — после закрытия его нельзя посмотреть повторно.
      </p>
      <code className="token-value">{token}</code>
      {copyFailed && <p className="field-error" role="alert">
        Не удалось скопировать автоматически — выделите значение вручную.
      </p>}
      <div className="dialog-actions justify-start">
        <CopyButton value={token} label="Скопировать токен" onResult={(ok) => setCopyFailed(!ok)} />
        <button className="button button-primary" autoFocus onClick={onClose}>Готово</button>
      </div>
      <p className="text-secondary-text">Создан: {formatDate(created)}.</p>
    </div>
  </Dialog>
}

function Command({ children }: { children: string }) {
  return <div className="code-line"><code>{children}</code><CopyButton value={children} label="Скопировать команду" /></div>
}

function AgentsGuide() {
  const origin = window.location.origin
  const mcp = `${origin}/mcp`
  const claudeConfig = JSON.stringify({ type: 'http', url: mcp, headers: { Authorization: 'Bearer ${TASKFLOW_MCP_TOKEN}' } })
  return (
    <section className="surface settings-card" aria-labelledby="agents-heading">
      <h2 id="agents-heading">Подключение ИИ-агентов</h2>
      <p className="text-secondary-text">
        Выпущенный токен передаётся как Bearer-токен. Не вставляйте его в команды и конфигурационные файлы —
        храните в переменной окружения <code>TASKFLOW_MCP_TOKEN</code>. В примерах ниже используется адрес этого
        приложения; после развёртывания он будет другим.
      </p>
      <h3>Документация REST API</h3>
      <p><a className="text-button" href="/api/v1/docs" target="_blank" rel="noreferrer">OpenAPI / Swagger UI</a></p>
      <h3>Адрес MCP-сервера</h3>
      <Command>{mcp}</Command>
      <h3>Codex CLI</h3>
      <Command>$env:TASKFLOW_MCP_TOKEN = Read-Host -MaskInput 'Персональный токен TaskFlow'</Command>
      <Command>{`codex mcp add taskflow --url ${mcp} --bearer-token-env-var TASKFLOW_MCP_TOKEN`}</Command>
      <Command>codex mcp list</Command>
      <h3>Claude Code</h3>
      <Command>{`'${claudeConfig}' | claude mcp add-json --scope local taskflow -`}</Command>
      <Command>claude mcp list</Command>
      <p className="text-secondary-text">
        Статус «Connected» в списке подтверждает подключение. Агент видит только доступные вам доски,
        задачи и входящие; удаление задач и управление досками через токен недоступны.
      </p>
    </section>
  )
}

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

  return <WorkspacePage title="Настройки аккаунта">
    <div className="settings-content">
      <section className="surface settings-card" aria-label="Текущий аккаунт">
        <h2>Аккаунт</h2>
        <dl><dt>Email</dt><dd>{user?.email}</dd></dl>
        {error && <p className="error-notice" role="alert">{error}</p>}
        <div><button className="button button-secondary" onClick={() => { void logout() }} disabled={pending}>
          <LogOut />{pending ? 'Выход…' : 'Выйти из аккаунта'}
        </button></div>
      </section>
      {user && <TokenCard userId={user.id} />}
      <AgentsGuide />
    </div>
  </WorkspacePage>
}
