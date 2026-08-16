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
