import { beforeEach, describe, expect, it } from 'vitest'
import { useHologramStore } from '../stores/hologram'

describe('hologram store', () => {
  beforeEach(() => {
    useHologramStore.setState({ mode: 'idle', taskName: null, progress: 0, dataIntensity: 0 })
  })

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
    expect(useHologramStore.getState().taskName).toBeNull()
    expect(useHologramStore.getState().progress).toBe(0)
  })

  it('clamps progress to 0..1 and rejects NaN', () => {
    useHologramStore.getState().setProgress(-0.5)
    expect(useHologramStore.getState().progress).toBe(0)
    useHologramStore.getState().setProgress(1.5)
    expect(useHologramStore.getState().progress).toBe(1)
    useHologramStore.getState().setProgress(NaN)
    expect(useHologramStore.getState().progress).toBe(0)
  })

  it('clamps data intensity to 0..1 and rejects NaN', () => {
    useHologramStore.getState().setDataIntensity(-0.5)
    expect(useHologramStore.getState().dataIntensity).toBe(0)
    useHologramStore.getState().setDataIntensity(1.5)
    expect(useHologramStore.getState().dataIntensity).toBe(1)
    useHologramStore.getState().setDataIntensity(NaN)
    expect(useHologramStore.getState().dataIntensity).toBe(0)
  })
})
