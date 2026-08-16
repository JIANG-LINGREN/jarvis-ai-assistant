import { describe, expect, it } from 'vitest'
import { useHologramStore } from '../stores/hologram'

describe('hologram store', () => {
  it('transitions between modes', () => {
    const s = useHologramStore.getState()
    s.setMode('speaking')
    expect(useHologramStore.getState().mode).toBe('speaking')
    s.setMode('data')
    expect(useHologramStore.getState().mode).toBe('data')
  })

  it('tracks task progress', () => {
    useHologramStore.getState().beginTask('上传文档')
    expect(useHologramStore.getState().mode).toBe('task')
    expect(useHologramStore.getState().taskName).toBe('上传文档')
    useHologramStore.getState().setProgress(0.5)
    expect(useHologramStore.getState().progress).toBe(0.5)
    useHologramStore.getState().endTask()
    expect(useHologramStore.getState().mode).toBe('idle')
  })
})
