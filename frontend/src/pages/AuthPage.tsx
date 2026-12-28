import { Eye, EyeOff } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { register } from '../api/auth'
import { ApiError, errorMessage } from '../api/client'
import { useSession } from '../hooks/session'

type FieldErrors = Partial<Record<'email' | 'password', string>>

export function AuthPage({ registration = false }: { registration?: boolean }) {
  const { notice, signIn } = useSession()
  const { state } = useLocation()
  const navigate = useNavigate()
  const emailInput = useRef<HTMLInputElement>(null)
  const passwordInput = useRef<HTMLInputElement>(null)
  const [email, setEmail] = useState(typeof state?.email === 'string' ? state.email : '')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [fields, setFields] = useState<FieldErrors>({})
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const validation: FieldErrors = {}
    if (!email.trim()) validation.email = 'Введите email.'
    else if (emailInput.current?.validity.typeMismatch) validation.email = 'Введите корректный email.'
    if (!password.trim()) validation.password = 'Введите пароль.'
    else if (password.length > 1024) validation.password = 'Пароль должен содержать не более 1024 символов.'
    setFields(validation)
    setError('')
    if (validation.email || validation.password) {
      (validation.email ? emailInput : passwordInput).current?.focus()
      return
    }

    setPending(true)
    try {
      const credentials = { email: email.trim(), password }
      if (registration) {
        const user = await register(credentials)
        navigate('/login', { replace: true, state: { email: user.email, registered: true } })
      } else {
        await signIn(credentials)
      }
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'email_already_registered') {
        setFields({ email: errorMessage(failure) })
      } else {
        setError(errorMessage(failure))
      }
    } finally {
      setPending(false)
    }
  }

  return (
    <main className="auth-layout">
      <section className="surface auth-card" aria-labelledby="auth-heading">
        <h1 id="auth-heading">{registration ? 'Регистрация' : 'Вход'}</h1>
        {!registration && state?.registered && <p className="success" role="status">Аккаунт создан. Теперь войдите.</p>}
        {!registration && notice && <p className="inline-notice" role="status">{notice}</p>}
        <form className="auth-form" noValidate onSubmit={submit}>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input id="email" ref={emailInput} type="email" required autoComplete="email" value={email}
              aria-invalid={Boolean(fields.email)} aria-describedby={fields.email ? 'email-error' : undefined}
              onChange={(event) => { setEmail(event.target.value); setFields({ ...fields, email: undefined }) }} />
            {fields.email && <p id="email-error" className="field-error" role="alert">{fields.email}</p>}
          </div>
          <div className="field">
            <label htmlFor="password">Пароль</label>
            <div className="password-input">
              <input id="password" ref={passwordInput} type={showPassword ? 'text' : 'password'} required
                autoComplete={registration ? 'new-password' : 'current-password'} maxLength={1024} value={password}
                aria-invalid={Boolean(fields.password)} aria-describedby={fields.password ? 'password-error' : undefined}
                onChange={(event) => { setPassword(event.target.value); setFields({ ...fields, password: undefined }) }} />
              <button type="button" className="icon-button" onClick={() => setShowPassword(!showPassword)}
                aria-label={showPassword ? 'Скрыть пароль' : 'Показать пароль'}
                title={showPassword ? 'Скрыть пароль' : 'Показать пароль'}>
                {showPassword ? <EyeOff /> : <Eye />}
              </button>
            </div>
            {fields.password && <p id="password-error" className="field-error" role="alert">{fields.password}</p>}
          </div>
          {error && <p className="error-notice" role="alert">{error}</p>}
          <button className="button button-primary" disabled={pending}>
            {registration ? (pending ? 'Регистрация…' : 'Зарегистрироваться') : (pending ? 'Вход…' : 'Войти')}
          </button>
        </form>
        <p className="auth-switch">
          {registration ? <>Уже есть аккаунт? <Link to="/login">Войти</Link></> : <Link to="/register">Создать аккаунт</Link>}
        </p>
      </section>
    </main>
  )
}
