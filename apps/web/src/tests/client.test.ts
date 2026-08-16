import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api } from '../api/client'

describe('api client error extraction', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('renders readable message from 422 detail array', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: [{ msg: 'Input should be a valid email' }] }),
      { status: 422, headers: { 'Content-Type': 'application/json' } },
    )))

    await expect(api.login('bad', 'x')).rejects.toMatchObject({ message: 'Input should be a valid email' })
    expect(ApiError).toBeDefined()
  })

  it('401 且刷新失败 → 派发 jarvis:logout 并抛「登录已过期」', async () => {
    const dispatched: Event[] = []
    vi.spyOn(window, 'dispatchEvent').mockImplementation((e) => { dispatched.push(e); return true })
    // 主请求与刷新请求全部 401：刷新不可续期
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'token expired' }),
      { status: 401, headers: { 'Content-Type': 'application/json' } },
    )))
    localStorage.removeItem('jarvis_access')
    localStorage.removeItem('jarvis_refresh')

    await expect(api.me()).rejects.toMatchObject({ status: 401, message: '登录已过期' })

    // 会话失效事件必须广播（Main.tsx 监听并跳 /login，auth store 兜底清状态）
    expect(dispatched.some((e) => e.type === 'jarvis:logout')).toBe(true)
  })

  it('401 但刷新成功 → 重放请求，不派发 logout', async () => {
    const dispatched: Event[] = []
    vi.spyOn(window, 'dispatchEvent').mockImplementation((e) => { dispatched.push(e); return true })
    localStorage.setItem('jarvis_access', 'stale-token')
    localStorage.setItem('jarvis_refresh', 'fresh-refresh')
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/auth/refresh')) {
        return new Response(JSON.stringify({
          access_token: 'new-access', refresh_token: 'new-refresh',
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response(JSON.stringify({ id: 'u1', email: 'a@b.c', display_name: 'A', role: 'admin', locale: 'zh-CN' }), {
        status: 200, headers: { 'Content-Type': 'application/json' },
      })
    })
    vi.stubGlobal('fetch', fetchMock)
    // 第一次 /me 401 → 刷新 → 重放成功
    fetchMock
      .mockImplementationOnce(async () => new Response('{"detail":"expired"}', { status: 401 }))

    const me = await api.me()
    expect(me.id).toBe('u1')
    expect(localStorage.getItem('jarvis_access')).toBe('new-access')
    expect(dispatched.some((e) => e.type === 'jarvis:logout')).toBe(false)
  })
})
