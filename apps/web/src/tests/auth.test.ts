import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuthStore } from '../stores/auth'

describe('auth store', () => {
  beforeEach(() => {
    localStorage.clear()
    useAuthStore.setState({ user: null, initialized: false })
    vi.restoreAllMocks()
  })

  it('login stores tokens and user', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: RequestInfo | URL) => {
      const u = String(url)
      if (u.endsWith('/auth/login')) {
        return new Response(JSON.stringify({ access_token: 'acc', refresh_token: 'ref' }), { status: 200 })
      }
      if (u.endsWith('/auth/me')) {
        return new Response(JSON.stringify({ id: 'u1', email: 'a@b.com', display_name: 'A', role: 'admin', locale: 'zh-CN' }), { status: 200 })
      }
      throw new Error('unexpected: ' + u)
    }))

    const store = useAuthStore.getState()
    await store.login('a@b.com', 'password123')
    expect(localStorage.getItem('jarvis_access')).toBe('acc')
    expect(useAuthStore.getState().user?.role).toBe('admin')
  })

  it('logout clears state', () => {
    useAuthStore.setState({ user: { id: 'u1', email: 'a', display_name: 'A', role: 'admin', locale: 'zh-CN' } })
    localStorage.setItem('jarvis_access', 'x')
    useAuthStore.getState().logout()
    expect(useAuthStore.getState().user).toBeNull()
    expect(localStorage.getItem('jarvis_access')).toBeNull()
  })
})
