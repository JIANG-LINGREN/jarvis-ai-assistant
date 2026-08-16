import { beforeEach, describe, expect, it, vi } from 'vitest'
import { streamChat } from '../api/sse'

function streamResponse(chunks: string[]): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      const encoder = new TextEncoder()
      for (const c of chunks) controller.enqueue(encoder.encode(c))
      controller.close()
    },
  })
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

describe('streamChat SSE parsing', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('flushes a tail event whose data line lacks the trailing blank line', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => streamResponse([
      'data: {"type":"delta","content":"a"}\n\n',
      'data: {"type":"delta","content":"b"}',
    ])))
    const seen: string[] = []
    await streamChat('s1', 'hi', (ev) => seen.push(`${ev.type}:${ev.content}`))
    expect(seen).toEqual(['delta:a', 'delta:b'])
  })

  it('ignores non-data and non-JSON lines', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      'data: {"type":"delta","content":"x"}\n\nnot a data line\nevent: done\n\ndata: not-json\n',
      { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
    )))
    const seen: string[] = []
    await streamChat('s1', 'hi', (ev) => seen.push(`${ev.type}:${ev.content}`))
    expect(seen).toEqual(['delta:x'])
  })

  it('rejects on non-ok responses', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('oops', { status: 500 })))
    await expect(streamChat('s1', 'hi', () => {})).rejects.toThrow('对话请求失败 (500)')
  })

  it('multi-byte UTF-8 split across chunks reassembles without mojibake', async () => {
    // 中文事件按单字节切分：TextDecoder(stream:true) 必须跨 chunk 重组成完整汉字
    const event = 'data: {"type":"delta","content":"你好，贾维斯"}\n\n'
    const bytes = new TextEncoder().encode(event)
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const b of bytes) controller.enqueue(new Uint8Array([b]))
        controller.close()
      },
    })
    vi.stubGlobal('fetch', vi.fn(async () => new Response(body, {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream' },
    })))
    const seen: string[] = []
    await streamChat('s1', 'hi', (ev) => seen.push(`${ev.type}:${ev.content}`))
    expect(seen).toEqual(['delta:你好，贾维斯'])
  })
})

describe('streamChat access token refresh on 401', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('401 → 续期成功 → 携带新 token 重放一次并正常消费事件流', async () => {
    const dispatched: Event[] = []
    vi.spyOn(window, 'dispatchEvent').mockImplementation((e) => { dispatched.push(e); return true })
    localStorage.setItem('jarvis_access', 'stale-token')
    localStorage.setItem('jarvis_refresh', 'fresh-refresh')
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/auth/refresh')) {
        return new Response(JSON.stringify({
          access_token: 'new-access', refresh_token: 'new-refresh',
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return streamResponse(['data: {"type":"delta","content":"续"}\n\n', 'data: {"type":"done","content":"续"}\n\n'])
    })
    vi.stubGlobal('fetch', fetchMock)
    // 第一次 /messages POST 过期 401 → 触发续期
    fetchMock.mockImplementationOnce(async () => new Response('expired', { status: 401 }))

    const seen: string[] = []
    await streamChat('s1', 'hi', (ev) => seen.push(`${ev.type}:${ev.content}`))
    expect(seen).toEqual(['delta:续', 'done:续'])
    expect(localStorage.getItem('jarvis_access')).toBe('new-access')
    // 重放请求携带新 access token
    const replay = fetchMock.mock.calls.at(-1)
    expect(String(replay?.[0])).toContain('/messages')
    expect(replay?.[1]?.headers).toMatchObject({ Authorization: 'Bearer new-access' })
    // 续期成功路径不得广播 logout
    expect(dispatched.some((e) => e.type === 'jarvis:logout')).toBe(false)
  })

  it('401 → 续期失败（无 refresh token）→ 广播 jarvis:logout 并抛「登录已过期」', async () => {
    const dispatched: Event[] = []
    vi.spyOn(window, 'dispatchEvent').mockImplementation((e) => { dispatched.push(e); return true })
    localStorage.removeItem('jarvis_access')
    localStorage.removeItem('jarvis_refresh')
    vi.stubGlobal('fetch', vi.fn(async () => new Response('expired', { status: 401 })))

    await expect(streamChat('s1', 'hi', () => {})).rejects.toThrow('登录已过期')
    expect(dispatched.some((e) => e.type === 'jarvis:logout')).toBe(true)
  })

  it('401 → 续期成功但重放仍 401 → 广播 jarvis:logout 并抛「登录已过期」', async () => {
    const dispatched: Event[] = []
    vi.spyOn(window, 'dispatchEvent').mockImplementation((e) => { dispatched.push(e); return true })
    localStorage.setItem('jarvis_access', 'stale-token')
    localStorage.setItem('jarvis_refresh', 'fresh-refresh')
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).includes('/auth/refresh')) {
        return new Response(JSON.stringify({
          access_token: 'x', refresh_token: 'y',
        }), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response('expired', { status: 401 })
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(streamChat('s1', 'hi', () => {})).rejects.toThrow('登录已过期')
    expect(dispatched.some((e) => e.type === 'jarvis:logout')).toBe(true)
  })
})
