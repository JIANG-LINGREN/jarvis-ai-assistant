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
    useChatStore.setState({ sessionId: 's1', messages: [], toolResults: [], streaming: false })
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

  it('recovers idle mode when the stream ends without a terminal event', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200, headers: { 'Content-Type': 'text/event-stream' } })))
    await useChatStore.getState().send('测试')
    expect(useChatStore.getState().streaming).toBe(false)
    expect(useHologramStore.getState().mode).toBe('idle')
  })

  it('appends the error message after partial deltas', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'delta', content: '部分回答' },
      { type: 'error', message: 'LLM 中断' },
    ])))
    await useChatStore.getState().send('测试')
    const assistant = useChatStore.getState().messages.find((m) => m.role === 'assistant')
    expect(assistant?.content).toBe('部分回答\n\n⚠ LLM 中断')
  })

  it('honors authoritative done content (output review redaction)', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'delta', content: '泄露原文' },
      { type: 'done', content: '[已审查]' },
    ])))
    await useChatStore.getState().send('测试')
    const assistant = useChatStore.getState().messages.find((m) => m.role === 'assistant')
    expect(assistant?.content).toBe('[已审查]')
  })

  it('captures tool results when a tool finishes with a result', async () => {
    const salesResult = { rows: [{ month: 1, product: 'A', region: '华东', revenue: 100 }], truncated: false }
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'tool', tool: { name: 'demo_sales_query', status: 'running' } },
      { type: 'tool', tool: { name: 'demo_sales_query', status: 'done', result: salesResult } },
      { type: 'done', content: '查询完成' },
    ])))
    await useChatStore.getState().send('查一下销售数据')
    expect(useChatStore.getState().toolResults).toEqual([
      { name: 'demo_sales_query', result: salesResult },
    ])
  })

  it('does not capture tool results without a done result payload', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'tool', tool: { name: 'demo_sales_query', status: 'running' } },
      { type: 'done', content: '完成' },
    ])))
    await useChatStore.getState().send('测试')
    expect(useChatStore.getState().toolResults).toEqual([])
  })

  it('ignores a tool done event without a result payload', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'tool', tool: { name: 'demo_sales_query', status: 'done' } },
      { type: 'done', content: '完成' },
    ])))
    await useChatStore.getState().send('测试')
    expect(useChatStore.getState().toolResults).toEqual([])
  })

  it('appends multiple tool results in stream order', async () => {
    const calcResult = { value: 42 }
    const salesResult = {
      rows: [{ month: 1, product: 'A', region: '华东', units: 1, revenue: 100 }],
      summary: { total_revenue: 100, total_units: 1, count: 1 },
      truncated: false,
    }
    vi.stubGlobal('fetch', vi.fn(async () => sseResponse([
      { type: 'tool', tool: { name: 'calculator', status: 'running' } },
      { type: 'tool', tool: { name: 'calculator', status: 'done', result: calcResult } },
      { type: 'tool', tool: { name: 'demo_sales_query', status: 'running' } },
      { type: 'tool', tool: { name: 'demo_sales_query', status: 'done', result: salesResult } },
      { type: 'done', content: '完成' },
    ])))
    await useChatStore.getState().send('测试')
    expect(useChatStore.getState().toolResults).toEqual([
      { name: 'calculator', result: calcResult },
      { name: 'demo_sales_query', result: salesResult },
    ])
  })

  it('clears tool results on reset', () => {
    useChatStore.setState({
      toolResults: [{ name: 'demo_sales_query', result: { rows: [] } }],
    })
    useChatStore.getState().reset()
    expect(useChatStore.getState().toolResults).toEqual([])
  })

  it('initSession is idempotent under concurrent invocation', async () => {
    const methods: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (_url: string | URL, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      methods.push(method)
      if (method === 'POST') {
        return new Response(JSON.stringify({ id: 'new-s1', title: '新会话' }), { status: 200 })
      }
      return new Response('[]', { status: 200 })
    }))
    useChatStore.setState({ sessionId: null, messages: [], streaming: false })
    await Promise.all([useChatStore.getState().initSession(), useChatStore.getState().initSession()])
    expect(methods.filter((m) => m === 'POST')).toHaveLength(1)
    expect(useChatStore.getState().sessionId).toBe('new-s1')
  })
})
