export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string) {
    super(code)
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: object
  signal?: AbortSignal
}

export async function request<T>(path: string, { method = 'GET', body, signal }: RequestOptions = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  if (method !== 'GET') headers.set('X-Requested-With', 'XMLHttpRequest')
  if (body !== undefined) headers.set('Content-Type', 'application/json')

  const response = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    cache: 'no-store',
    signal,
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new ApiError(response.status, typeof error?.code === 'string' ? error.code : 'unknown_error')
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case 'invalid_credentials': return 'Неверный email или пароль.'
      case 'email_already_registered': return 'Аккаунт с таким email уже существует.'
      case 'csrf_failed': return 'Не удалось подтвердить запрос. Обновите страницу и попробуйте снова.'
      case 'validation_error': return 'Проверьте email и пароль.'
    }
    return 'Не удалось выполнить запрос. Попробуйте снова.'
  }
  return 'Не удалось связаться с сервером. Проверьте подключение и попробуйте снова.'
}
