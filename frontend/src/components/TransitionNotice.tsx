import { useEffect, useState } from 'react'

export function TransitionNotice({ message, className, error = false }: {
  message: string; className: string; error?: boolean
}) {
  const [last, setLast] = useState({ message, error })
  useEffect(() => {
    if (message) { setLast({ message, error }); return }
    const timer = window.setTimeout(() => setLast({ message: '', error: false }), 160)
    return () => window.clearTimeout(timer)
  }, [message, error])
  const current = message ? { message, error } : last
  return (
    <p className={`transition-notice ${className} ${current.error ? 'error-notice' : ''}`}
      data-visible={Boolean(message)} aria-hidden={!message}
      role={message && error ? 'alert' : 'status'}>{current.message}</p>
  )
}
