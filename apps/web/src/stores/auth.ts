import { create } from 'zustand'
import { api } from '../api/client'

export interface Me {
  id: string
  email: string
  display_name: string
  role: string
  locale: string
}

interface AuthState {
  user: Me | null
  initialized: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
  bootstrap: () => Promise<void>
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  initialized: false,
  login: async (email, password) => {
    const pair = await api.login(email, password)
    localStorage.setItem('jarvis_access', pair.access_token)
    localStorage.setItem('jarvis_refresh', pair.refresh_token)
    const user = await api.me()
    set({ user })
  },
  logout: () => {
    localStorage.removeItem('jarvis_access')
    localStorage.removeItem('jarvis_refresh')
    set({ user: null })
  },
  bootstrap: async () => {
    try {
      const user = await api.me()
      set({ user, initialized: true })
    } catch {
      set({ user: null, initialized: true })
    }
  },
}))

// API 客户端在刷新令牌失败时派发 jarvis:logout（401 且无法续期），此处兜底清空本地状态。
if (typeof window !== 'undefined') {
  window.addEventListener('jarvis:logout', () => useAuthStore.getState().logout())
}
