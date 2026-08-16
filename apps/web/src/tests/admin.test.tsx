import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Admin from '../pages/Admin'

// vi.mock factory 只能引用 hoisted 变量，故用 vi.hoisted 托起 api / navigate / ApiError / auth user 句柄
const { apiMock, navigateMock, ApiErrorMock, mockAuthUser } = vi.hoisted(() => {
  class ApiErrorMock extends Error {
    constructor(public status: number, message: string) {
      super(message)
    }
  }
  return {
    apiMock: { get: vi.fn(), patch: vi.fn() },
    navigateMock: vi.fn(),
    ApiErrorMock,
    mockAuthUser: { id: 'u1', email: 'a@b.c', display_name: 'A', role: 'admin', locale: 'zh-CN' },
  }
})

vi.mock('../api/client', () => ({ api: apiMock, ApiError: ApiErrorMock }))
vi.mock('react-router-dom', () => ({ useNavigate: () => navigateMock }))
// StatusBar 用选择器形式 useAuthStore((s) => s.user)，Admin 用无参形式 —— mock 兼容两种调用
vi.mock('../stores/auth', () => ({
  useAuthStore: (selector?: (s: { user: typeof mockAuthUser }) => unknown) =>
    selector ? selector({ user: mockAuthUser }) : { user: mockAuthUser },
}))

const users = [
  { id: 'u1', email: 'admin@jarvis.ai', display_name: '管理员', role: 'admin', is_active: true },
  { id: 'u2', email: 'user@jarvis.ai', display_name: '普通用户', role: 'user', is_active: false },
]
const stats = { sessions_7d: 12, messages_7d: 345, tokens_7d: 89012, documents: 7, users: 2 }
const logs = [
  { id: 'log1', action: 'user.login', detail: { email: 'admin@jarvis.ai' }, created_at: '2026-08-16T00:00:00Z' },
]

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

  it('patch reject → 渲染错误文案、行状态不变、busy 复位按钮恢复可点', async () => {
    apiMock.patch.mockRejectedValueOnce(new Error('403 forbidden'))
    render(<Admin />)

    const btn = await screen.findByRole('button', { name: '○ 停用' })
    fireEvent.click(btn)

    expect(await screen.findByText('403 forbidden')).toBeInTheDocument()
    // 行状态不变：仍显示「○ 停用」
    expect(screen.getByRole('button', { name: '○ 停用' })).toBeInTheDocument()
    // busy 复位：按钮不再 disabled
    await waitFor(() => expect(screen.getByRole('button', { name: '○ 停用' })).not.toBeDisabled())
    expect(apiMock.patch).toHaveBeenCalledTimes(1)
  })

  it('users 拉取 401（ApiError）→ navigate("/") 兜底跳回主界面', async () => {
    apiMock.get.mockImplementation((path: string) => {
      if (path === '/admin/users') return Promise.reject(new ApiErrorMock(401, '登录已过期'))
      if (path === '/admin/logs?limit=20') return Promise.resolve([])
      return Promise.resolve(stats)
    })
    render(<Admin />)
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith('/'))
  })

  it('users 拉取 500（非 401/403）→ 显示错误文案而非踢回主界面', async () => {
    apiMock.get.mockImplementation((path: string) => {
      if (path === '/admin/users') return Promise.reject(new ApiErrorMock(500, '服务器内部错误'))
      if (path === '/admin/logs?limit=20') return Promise.resolve([])
      return Promise.resolve(stats)
    })
    render(<Admin />)
    expect(await screen.findByText('用户列表加载失败：服务器内部错误')).toBeInTheDocument()
    expect(navigateMock).not.toHaveBeenCalled()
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

  it('当前用户（me）行按钮 disabled 并提示「不能停用自己」，他人行不受影响', async () => {
    render(<Admin />)
    const selfBtn = await screen.findByRole('button', { name: '● 启用' })
    expect(selfBtn).toBeDisabled()
    expect(selfBtn).toHaveAttribute('title', '不能停用自己')
    expect(screen.getByRole('button', { name: '○ 停用' })).not.toBeDisabled()
  })

  it('patch 进行中：busyId 锁全表（含他行按钮 disabled），完成后复位可点', async () => {
    // deferred promise：手动控制 patch 的 pending 窗口
    let resolvePatch!: (v: { ok: boolean }) => void
    apiMock.patch.mockImplementationOnce(
      () => new Promise((res) => { resolvePatch = res }),
    )
    render(<Admin />)

    const btn = await screen.findByRole('button', { name: '○ 停用' })
    fireEvent.click(btn)

    // pending：该行按钮立即 disabled（busyId 已置位）
    expect(btn).toBeDisabled()
    // 全表锁定：me 行（本来 disabled）+ 被点行 = 恰好 2 个禁用按钮
    const disabled = document.querySelectorAll('button[disabled]')
    expect(disabled.length).toBe(2)

    resolvePatch({ ok: true })
    // 完成后：busyId 复位，u2 行按钮恢复可点并翻转状态
    await waitFor(() => {
      const enabled = document.querySelectorAll('button:not([disabled])')
      expect([...enabled].some((b) => b.textContent === '● 启用')).toBe(true)
    })
    expect(screen.queryByRole('button', { name: '○ 停用' })).not.toBeInTheDocument()
  })
})
