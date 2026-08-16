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
  streaming: boolean
  initSession: () => Promise<void>
  send: (content: string) => Promise<void>
  reset: () => void
}

export const useChatStore = create<ChatState>((set, get) => ({
  sessionId: null,
  messages: [],
  streaming: false,

  initSession: async () => {
    const sessions = await api.get<{ id: string; title: string }[]>('/chat/sessions')
    if (sessions.length > 0) {
      set({ sessionId: sessions[0]!.id })
      const msgs = await api.get<ChatMessage[]>(`/chat/sessions/${sessions[0]!.id}/messages`)
      set({ messages: msgs })
    } else {
      const created = await api.post<{ id: string; title: string }>('/chat/sessions', {})
      set({ sessionId: created.id, messages: [] })
    }
  },

  send: async (content) => {
    const { sessionId } = get()
    if (!sessionId || get().streaming) return
    set({ streaming: true })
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
            }
            break
          case 'done':
            useHologramStore.getState().setMode('idle')
            break
          case 'error':
            useHologramStore.getState().setMode('idle')
            set({
              messages: get().messages.map((m) =>
                m.id === assistantMsg.id
                  ? { ...m, content: m.content || `⚠ ${ev.message ?? '未知错误'}` }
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
      set({ streaming: false })
    }
  },

  reset: () => set({ sessionId: null, messages: [], streaming: false }),
}))
