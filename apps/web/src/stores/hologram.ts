import { create } from 'zustand'

export type HologramMode = 'idle' | 'speaking' | 'data' | 'task'

interface HologramState {
  mode: HologramMode
  taskName: string | null
  progress: number // 0..1
  dataIntensity: number // 0..1，数据流密度
  setMode: (mode: HologramMode) => void
  beginTask: (name: string) => void
  setProgress: (p: number) => void
  endTask: () => void
  setDataIntensity: (v: number) => void
}

export const useHologramStore = create<HologramState>((set) => ({
  mode: 'idle',
  taskName: null,
  progress: 0,
  dataIntensity: 0,
  setMode: (mode) => set({ mode }),
  beginTask: (taskName) => set({ mode: 'task', taskName, progress: 0 }),
  setProgress: (progress) => set({ progress: Number.isFinite(progress) ? Math.min(1, Math.max(0, progress)) : 0 }),
  endTask: () => set({ mode: 'idle', taskName: null, progress: 0 }),
  setDataIntensity: (dataIntensity) => set({ dataIntensity: Number.isFinite(dataIntensity) ? Math.min(1, Math.max(0, dataIntensity)) : 0 }),
}))
