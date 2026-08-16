import { refreshAccessToken } from './client'

export interface SSEEventData {
  type: 'delta' | 'citations' | 'tool' | 'done' | 'error'
  content?: string
  items?: { document_title: string; snippet: string }[]
  tool?: { name: string; status: string; result?: unknown; message?: string }
  usage?: { prompt_tokens?: number; completion_tokens?: number }
  message?: string
}

/** POST 对话消息，返回原始响应（调用方负责状态检查/401 重放）。请求体为
 * JSON 字符串、可安全缓存重放——这是 401 续期后重放一次的前提。 */
async function postMessage(
  sessionId: string,
  content: string,
  token: string | null,
  signal?: AbortSignal,
): Promise<Response> {
  return fetch(`/api/v1/chat/sessions/${sessionId}/messages`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ content }),
    signal,
  })
}

/** POST 对话并消费 SSE 流 */
export async function streamChat(
  sessionId: string,
  content: string,
  onEvent: (ev: SSEEventData) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = localStorage.getItem('jarvis_access')
  let res = await postMessage(sessionId, content, token, signal)
  if (res.status === 401) {
    // 与 REST 客户端同一续期契约（client.ts refreshAccessToken 带单飞守卫）：
    // 闲置超 15 分钟后 access token 过期 → 先续期，成功则携带新 token 重放
    // 一次 POST；续期失败或重放仍 401 → 会话失效，广播 logout 并抛中文文案
    // （与 client.ts 的「登录已过期」行为一致）。
    const refreshed = await refreshAccessToken()
    if (refreshed) {
      const fresh = localStorage.getItem('jarvis_access')
      res = await postMessage(sessionId, content, fresh, signal)
    }
    if (!refreshed || res.status === 401) {
      window.dispatchEvent(new Event('jarvis:logout'))
      throw new Error('登录已过期')
    }
  }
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
