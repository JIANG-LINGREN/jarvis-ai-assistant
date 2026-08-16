import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Admin from '../pages/Admin'

// vi.mock factory 只能引用 hoisted 变量，故用 vi.hoisted 托起 api 与 navigate 句柄
const { apiMock, navigateMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(), patch: vi.fn() },
  navigateMock: vi.fn(),
}))

vi.mock('../api/client', () => ({ api: apiMock }))
vi.mock('react-router-dom', () => ({ useNavigate: () => navigateMock }))

const users = [
  { id: 'u1', email: 'admin@jarvis.ai', display_name: '管理员', role: 'admin', is_active: true },
  { id: 'u2', email: 'user@jarvis.ai', display_name: '普通用户', role: 'user', is_active: false },
]
const stats = { sessions_7d: 12, messages_7d: 345, tokens_7d: 89012, documents: 7, users: 2 }
const logs = [{ action: 'user.login', detail: { email: 'admin@jarvis.ai' }, created_at: '2026-08-16T00:00:00Z' }]

describe('Admin 管理控制台 · M5-3', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
    // StatusBar 的 healthz 探测不产生真实网络请求
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no network')))
    apiMock.get.mockImplementation((path: string) => {
      if (path === '/admin/users') return Promise.resolve(users)
      if (path === '/admin/dashboard/stats') return Promise.resolve(stats)
      if (path === '/admin/logs?limit=20') return Promise.resolve(logs)
      return Promise.resolve({})
    })
  })

  it('渲染 5 个统计卡片数值、用户表 2 行与审计日志 action 文案', async () => {
    render(<Admin />)

    expect(screen.getByText('管理控制台')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '← 返回主界面' })).toBeInTheDocument()

    expect(await screen.findByText('会话 (7天)')).toBeInTheDocument()
    for (const v of ['12', '345', '89012', '7', '2']) {
      expect(screen.getByText(v)).toBeInTheDocument()
    }

    expect(screen.getByText('管理员')).toBeInTheDocument()
    expect(screen.getByText('普通用户')).toBeInTheDocument()
    expect(screen.getByText('admin@jarvis.ai')).toBeInTheDocument()
    expect(screen.getByText('user@jarvis.ai')).toBeInTheDocument()
    expect(screen.getByText('ADMIN')).toBeInTheDocument()
    expect(screen.getByText('USER')).toBeInTheDocument()

    expect(screen.getByText('user.login')).toBeInTheDocument()
  })

  it('toggleActive：点击停用用户 → patch 传 is_active:true 且行状态更新为「● 启用」', async () => {
    render(<Admin />)

    const btn = await screen.findByRole('button', { name: '○ 停用' })
    fireEvent.click(btn)

    await waitFor(() => expect(apiMock.patch).toHaveBeenCalledWith('/admin/users/u2', { is_active: true }))
    expect(screen.queryByRole('button', { name: '○ 停用' })).not.toBeInTheDocument()
    expect((await screen.findAllByRole('button', { name: '● 启用' })).length).toBe(2)
  })

  it('users 拉取失败（reject）→ navigate("/") 兜底跳回主界面', async () => {
    apiMock.get.mockImplementation((path: string) => {
      if (path === '/admin/users') return Promise.reject(new Error('401'))
      if (path === '/admin/logs?limit=20') return Promise.resolve([])
      return Promise.resolve(stats)
    })
    render(<Admin />)
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith('/'))
  })

  it('logs 为空 → 渲染「暂无日志」', async () => {
    apiMock.get.mockImplementation((path: string) => {
      if (path === '/admin/users') return Promise.resolve(users)
      if (path === '/admin/dashboard/stats') return Promise.resolve(stats)
      return Promise.resolve([])
    })
    render(<Admin />)
    expect(await screen.findByText('暂无日志')).toBeInTheDocument()
  })
})
