import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import StatusBar from '../components/hud/StatusBar'
import { useAuthStore } from '../stores/auth'
import { useSystemStore } from '../stores/system'

describe('StatusBar · API 健康探测', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    useSystemStore.setState({ apiOnline: false, wsOnline: false, now: '', notifications: [] })
    useAuthStore.setState({ user: null, initialized: true })
  })

  it('healthz 成功 → apiOnline 置 true（绿点）', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"status":"ok"}', { status: 200 })))
    render(<StatusBar />)
    await waitFor(() => expect(useSystemStore.getState().apiOnline).toBe(true))
    // fetch 探针只打 healthz，不打其他路径
    expect(fetch).toHaveBeenCalledWith('/api/v1/healthz')
  })

  it('healthz 失败/断网 → apiOnline 保持 false，不抛错', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('network down')))
    render(<StatusBar />)
    // 失败路径被吞掉（.catch(() => {})），渲染不崩溃
    expect(screen.getByText('API')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 20))
    expect(useSystemStore.getState().apiOnline).toBe(false)
  })

  it('卸载再挂载 → 重新探测一次（健康状态不过期）', async () => {
    const fetchMock = vi.fn(async () => new Response('{"status":"ok"}', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const { unmount } = render(<StatusBar />)
    await waitFor(() => expect(useSystemStore.getState().apiOnline).toBe(true))
    unmount()
    render(<StatusBar />)
    await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2))
  })
})
