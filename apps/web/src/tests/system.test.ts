import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useSystemStore } from '../stores/system'

describe('system store', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  beforeEach(() => {
    useSystemStore.setState({ apiOnline: false, wsOnline: false, now: '', notifications: [] })
  })

  it('sets api and ws online flags', () => {
    useSystemStore.getState().setApiOnline(true)
    useSystemStore.getState().setWsOnline(true)
    expect(useSystemStore.getState().apiOnline).toBe(true)
    expect(useSystemStore.getState().wsOnline).toBe(true)
    useSystemStore.getState().setApiOnline(false)
    expect(useSystemStore.getState().apiOnline).toBe(false)
  })

  // 计划规定的通知上限公式：保留最近 4 条并追加新消息，最多 5 条。
  it('caps notifications at 5, dropping the oldest', () => {
    const s = useSystemStore.getState()
    for (const m of ['a', 'b', 'c', 'd', 'e', 'f']) {
      s.notify(m)
    }
    expect(useSystemStore.getState().notifications).toEqual(['b', 'c', 'd', 'e', 'f'])
  })

  it('tick refreshes the clock display', () => {
    expect(useSystemStore.getState().now).toBe('')
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-08-16T09:30:45'))
    useSystemStore.getState().tick()
    const now = useSystemStore.getState().now
    expect(now).not.toBe('')
    expect(now).toBe(new Date('2026-08-16T09:30:45').toLocaleTimeString('zh-CN', { hour12: false }))
  })
})
