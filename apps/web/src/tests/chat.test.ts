import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useChatStore } from '../stores/chat'
import { useHologramStore } from '../stores/hologram'

function sseResponse(events: unknown[]): Response {
  const body = events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

describe('chat store', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    useChatStore.setState({ sessionId: 's1', messages: [], streaming: false })
    useHologramStore.setState({ mode: 'idle' })
  })

  it('appends streamed deltas and clears on done', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'delta', content: '你好' },
      { type: 'delta', content: '，贾维斯在线。' },
      { type: 'done', content: '你好，贾维斯在线。' },
    ])))
    await useChatStore.getState().send('你好')
    const messages = useChatStore.getState().messages
    const assistant = messages.find((m) => m.role === 'assistant')
    expect(assistant?.content).toBe('你好，贾维斯在线。')
    expect(useHologramStore.getState().mode).toBe('idle')
  })

  it('surfaces errors into the assistant bubble', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'error', message: 'LLM 未配置' },
    ])))
    await useChatStore.getState().send('测试')
    const assistant = useChatStore.getState().messages.find((m) => m.role === 'assistant')
    expect(assistant?.content).toContain('LLM 未配置')
  })
})
