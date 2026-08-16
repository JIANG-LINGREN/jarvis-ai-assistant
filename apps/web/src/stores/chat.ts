import { create } from 'zustand'
import { streamChat, type SSEEventData } from '../api/sse'
import { api } from '../api/client'
import { useHologramStore } from './hologram'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'tool'
  content: string
  citations?: { document_title: string; snippet: string }[]
  created_at: string
}

interface ChatState {
  sessionId: string | null
  messages: ChatMessage[]
  toolResults: { name: string; result?: unknown }[]
  streaming: boolean
  initSession: () => Promise<void>
  send: (content: string) => Promise<void>
  reset: () => void
}

/** initSession 并发幂等守卫（StrictMode 双 effect / 快速重挂载） */
let initInflight: Promise<void> | null = null

export const useChatStore = create<ChatState>((set, get) => ({
  sessionId: null,
  messages: [],
  toolResults: [],
  streaming: false,

  initSession: () => {
    if (get().sessionId || initInflight) return initInflight ?? Promise.resolve()
    initInflight = (async () => {
      const sessions = await api.get<{ id: string; title: string }[]>('/chat/sessions')
      if (sessions.length > 0) {
        set({ sessionId: sessions[0]!.id })
        const msgs = await api.get<ChatMessage[]>(`/chat/sessions/${sessions[0]!.id}/messages`)
        set({ messages: msgs })
      } else {
        const created = await api.post<{ id: string; title: string }>('/chat/sessions', {})
        set({ sessionId: created.id, messages: [] })
      }
    })().finally(() => {
      initInflight = null
    })
    return initInflight
  },

  send: async (content) => {
    const { sessionId } = get()
    if (!sessionId || get().streaming) return
    set({ streaming: true })
    let terminal = false // 收到 done/error 才算正常终止，否则（静默断流）finally 兜底复位
    // 工具失败备注：done.content 会替换助手气泡正文（输出审查权威文本），
    // 备注须独立留存并在替换后拼回，否则工具错误在真实流（error 后必跟 done）中被吞掉
    const toolErrors: string[] = []
    const userMsg: ChatMessage = {
      id: `local-${Date.now()}`, role: 'user', content, created_at: new Date().toISOString(),
    }
    const assistantMsg: ChatMessage = {
      id: `local-${Date.now() + 1}`, role: 'assistant', content: '', created_at: new Date().toISOString(),
    }
    set({ messages: [...get().messages, userMsg, assistantMsg] })
    useHologramStore.getState().setMode('speaking')

    try {
      await streamChat(sessionId, content, (ev: SSEEventData) => {
        switch (ev.type) {
          case 'delta':
            set({
              messages: get().messages.map((m) =>
                m.id === assistantMsg.id ? { ...m, content: m.content + (ev.content ?? '') } : m,
              ),
            })
            break
          case 'citations':
            set({
              messages: get().messages.map((m) =>
                m.id === assistantMsg.id ? { ...m, citations: ev.items } : m,
              ),
            })
            break
          case 'tool':
            if (ev.tool?.status === 'running') {
              useHologramStore.getState().beginTask(`执行工具：${ev.tool.name}`)
            } else {
              useHologramStore.getState().endTask()
              if (ev.tool?.status === 'done' && ev.tool.result) {
                set({ toolResults: [...get().toolResults, { name: ev.tool.name, result: ev.tool.result }] })
              } else if (ev.tool?.status === 'error') {
                // 工具失败必须对用户可见：endTask 只复位 hologram，
                // ev.tool.message 无处展示 → 写入助手气泡
                const note = `\n\n⚠ 工具「${ev.tool.name}」失败：${ev.tool.message ?? '未知错误'}`
                toolErrors.push(note)
                set({
                  messages: get().messages.map((m) =>
                    m.id === assistantMsg.id ? { ...m, content: `${m.content}${note}` } : m,
                  ),
                })
              }
            }
            break
          case 'done':
            terminal = true
            useHologramStore.getState().setMode('idle')
            // done.content 为权威最终文本（含输出审查替换文案与 strip 归一化），替换而非拼接；
            // 已上屏的工具失败备注不属模型文本，须拼回保留
            if (ev.content) {
              const finalContent = `${ev.content}${toolErrors.join('')}`
              set({
                messages: get().messages.map((m) =>
                  m.id === assistantMsg.id ? { ...m, content: finalContent } : m,
                ),
              })
            }
            break
          case 'error':
            terminal = true
            useHologramStore.getState().setMode('idle')
            set({
              messages: get().messages.map((m) =>
                m.id === assistantMsg.id
                  ? { ...m, content: `${m.content}\n\n⚠ ${ev.message ?? '未知错误'}` }
                  : m,
              ),
            })
            break
        }
      })
    } catch (err) {
      useHologramStore.getState().setMode('idle')
      set({
        messages: get().messages.map((m) =>
          m.id === assistantMsg.id ? { ...m, content: `⚠ ${(err as Error).message}` } : m,
        ),
      })
    } finally {
      // 流被静默截断（无 done/error）时兜底复位 hologram，避免永久卡在 speaking
      if (!terminal) useHologramStore.getState().setMode('idle')
      set({ streaming: false })
    }
  },

  reset: () => set({ sessionId: null, messages: [], toolResults: [], streaming: false }),
}))
