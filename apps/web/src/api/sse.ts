export interface SSEEventData {
  type: 'delta' | 'citations' | 'tool' | 'done' | 'error'
  content?: string
  items?: { document_title: string; snippet: string }[]
  tool?: { name: string; status: string; result?: unknown; message?: string }
  usage?: { prompt_tokens?: number; completion_tokens?: number }
  message?: string
}

/** POST 对话并消费 SSE 流 */
export async function streamChat(
  sessionId: string,
  content: string,
  onEvent: (ev: SSEEventData) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('jarvis_access')
  const res = await fetch(`/api/v1/chat/sessions/${sessionId}/messages`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ content }),
    signal,
  })
  if (!res.ok || !res.body) throw new Error(`对话请求失败 (${res.status})`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const events = buffer.split('\n\n')
    buffer = events.pop() ?? ''
    for (const raw of events) {
      const line = raw.split('\n').find((l) => l.startsWith('data:'))
      if (!line) continue
      try {
        onEvent(JSON.parse(line.slice(5).trim()) as SSEEventData)
      } catch {
        // 忽略不可解析的片段
      }
    }
  }
  // 排空尾部 buffer + decoder flush（连接恰在最终 data: 行未写全 \n\n 时截断，事件滞留于此）
  buffer += decoder.decode()
  const tail = buffer.trim()
  if (tail) {
    const line = tail.split('\n').find((l) => l.startsWith('data:'))
    if (line) {
      try {
        onEvent(JSON.parse(line.slice(5).trim()) as SSEEventData)
      } catch {
        // 忽略不可解析的片段
      }
    }
  }
}
