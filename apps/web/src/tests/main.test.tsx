import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import Main from '../pages/Main'

// R3F/three.js 无法在 jsdom 中渲染：HologramStage 必须 mock 为普通 div。
// 其余面板与主界面逻辑无关，同样降级为占位 div，保持 smoke 测试纯净。
vi.mock('../components/hologram/HologramStage', () => ({
  default: () => <div data-testid="hologram-stage" />,
}))
vi.mock('../components/hud/ChatPanel', () => ({
  default: () => <div data-testid="chat-panel" />,
}))
vi.mock('../components/hud/ContextCards', () => ({
  default: () => <div data-testid="context-cards" />,
}))
vi.mock('../components/hud/StatusBar', () => ({
  default: () => <div data-testid="status-bar" />,
}))

describe('Main 主界面 · smoke', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('渲染三栏骨架与全息核心标签', () => {
    render(<Main />)
    expect(screen.getByTestId('status-bar')).toBeInTheDocument()
    expect(screen.getByTestId('chat-panel')).toBeInTheDocument()
    expect(screen.getByTestId('hologram-stage')).toBeInTheDocument()
    expect(screen.getByTestId('context-cards')).toBeInTheDocument()
    expect(screen.getByText('HOLOGRAPHIC CORE // 全息核心')).toBeInTheDocument()
  })

  it('监听 jarvis:logout：令牌失效事件 → 跳转 /login', () => {
    // jsdom 的 location.href setter 不可重定义，整体替换 window.location 以捕获跳转
    const original = Object.getOwnPropertyDescriptor(window, 'location')!
    const fakeLocation = { href: 'http://localhost/' }
    Object.defineProperty(window, 'location', {
      value: fakeLocation, configurable: true, writable: true,
    })
    try {
      render(<Main />)
      fireEvent(window, new Event('jarvis:logout'))
      expect(fakeLocation.href).toBe('/login')
    } finally {
      Object.defineProperty(window, 'location', original)
    }
  })
})
