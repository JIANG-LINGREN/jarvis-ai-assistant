// 令牌存 localStorage（可被 XSS 读取，CSP 缓解）而非 httpOnly cookie：
// 无 CSRF 面（Bearer header ≠ cookie），换取简单的前后端契约；生产阶段可迁移。
const BASE = '/api/v1'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

async function request<T>(path: string, options: RequestInit = {}, retried = false): Promise<T> {
  const token = localStorage.getItem('jarvis_access')
  const headers: Record<string, string> = { 'Content-Type': 'application/json', ...(options.headers as Record<string, string>) }
  if (token) headers['Authorization'] = `Bearer ${token}`
  const res = await fetch(`${BASE}${path}`, { ...options, headers })
  if (res.status === 401 && !retried) {
    const ok = await refreshAccessToken()
    if (ok) return request<T>(path, options, true)
    window.dispatchEvent(new Event('jarvis:logout'))
    throw new ApiError(401, '登录已过期')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const detail = (body as { detail?: unknown }).detail
    const message =
      typeof detail === 'string' ? detail :
      Array.isArray(detail) ? detail.map((d) => (d as { msg?: string }).msg ?? '').filter(Boolean).join('；') :
      `请求失败 (${res.status})`
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

let refreshInflight: Promise<boolean> | null = null

export function refreshAccessToken(): Promise<boolean> {
  if (refreshInflight) return refreshInflight
  refreshInflight = doRefresh().finally(() => { refreshInflight = null })
  return refreshInflight
}

async function doRefresh(): Promise<boolean> {
  const refresh = localStorage.getItem('jarvis_refresh')
  if (!refresh) return false
  try {
    const r = await fetch(`${BASE}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    })
    if (!r.ok) return false
    const data = (await r.json()) as { access_token: string; refresh_token: string }
    localStorage.setItem('jarvis_access', data.access_token)
    localStorage.setItem('jarvis_refresh', data.refresh_token)
    return true
  } catch {
    return false
  }
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; refresh_token: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<{ id: string; email: string; display_name: string; role: string; locale: string }>('/auth/me'),
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body: unknown) => request<T>(path, { method: 'POST', body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) => request<T>(path, { method: 'PATCH', body: JSON.stringify(body) }),
}
