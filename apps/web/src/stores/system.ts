import { create } from 'zustand'

interface SystemState {
  apiOnline: boolean
  wsOnline: boolean
  now: string
  notifications: string[]
  setApiOnline: (v: boolean) => void
  setWsOnline: (v: boolean) => void
  tick: () => void
  notify: (msg: string) => void
}

export const useSystemStore = create<SystemState>((set) => ({
  apiOnline: false,
  wsOnline: false,
  now: new Date().toLocaleTimeString('zh-CN', { hour12: false }),
  notifications: [],
  setApiOnline: (apiOnline) => set({ apiOnline }),
  setWsOnline: (wsOnline) => set({ wsOnline }),
  tick: () => set({ now: new Date().toLocaleTimeString('zh-CN', { hour12: false }) }),
  notify: (msg) => set((s) => ({ notifications: [...s.notifications.slice(-4), msg] })),
}))
