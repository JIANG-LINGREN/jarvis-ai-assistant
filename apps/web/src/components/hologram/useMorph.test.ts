import { describe, expect, it } from 'vitest'
import { paramsForMode, type MorphParams } from './useMorph'
import type { HologramMode } from '../../stores/hologram'

const PARAM_KEYS: (keyof MorphParams)[] = [
  'ringSpeed',
  'ringPulse',
  'particleFlow',
  'particleSize',
  'progressArc',
  'glowIntensity',
  'globeOpacity',
]

describe('paramsForMode', () => {
  const modes: HologramMode[] = ['idle', 'speaking', 'data', 'task']

  it.each(modes)('returns the full expected shape for %s mode', (mode) => {
    const p = paramsForMode(mode, 0.4, 0.6)
    for (const key of PARAM_KEYS) {
      expect(typeof p[key]).toBe('number')
      expect(Number.isFinite(p[key])).toBe(true)
    }
  })

  it('speaking mode: fast rings, strong pulse, bright glow', () => {
    const p = paramsForMode('speaking', 0, 0)
    expect(p.ringSpeed).toBe(2.2)
    expect(p.ringPulse).toBeGreaterThan(0.5)
    expect(p.glowIntensity).toBeGreaterThan(1)
    expect(p.progressArc).toBe(0)
  })

  it('data mode: full particle flow', () => {
    const p = paramsForMode('data', 0, 0)
    expect(p.particleFlow).toBe(1)
    expect(p.particleSize).toBeGreaterThan(0.05)
  })

  it('task mode: progressArc equals the passed progress', () => {
    expect(paramsForMode('task', 0, 0).progressArc).toBe(0)
    expect(paramsForMode('task', 0.25, 0.5).progressArc).toBe(0.25)
    expect(paramsForMode('task', 1, 0.5).progressArc).toBe(1)
  })

  it('non-task modes keep progressArc at 0', () => {
    for (const mode of ['idle', 'speaking', 'data'] as const) {
      expect(paramsForMode(mode, 0.7, 0.7).progressArc).toBe(0)
    }
  })

  it('returns idle defaults', () => {
    expect(paramsForMode('idle', 0.9, 0.9)).toEqual({
      ringSpeed: 1,
      ringPulse: 0.15,
      particleFlow: 0.15,
      particleSize: 0.04,
      progressArc: 0,
      glowIntensity: 1,
      globeOpacity: 1,
    })
  })

  it('speaking mode: exact param values', () => {
    expect(paramsForMode('speaking', 0, 0)).toEqual({
      ringSpeed: 2.2,
      ringPulse: 0.8,
      particleFlow: 0.3,
      particleSize: 0.045,
      progressArc: 0,
      glowIntensity: 1.4,
      globeOpacity: 0.85,
    })
  })

  it('data mode: exact param values', () => {
    expect(paramsForMode('data', 0, 0)).toEqual({
      ringSpeed: 1.4,
      ringPulse: 0.4,
      particleFlow: 1,
      particleSize: 0.06,
      progressArc: 0,
      glowIntensity: 1.0,
      globeOpacity: 0.6,
    })
  })

  it('task mode: exact param values with progressArc from passed progress', () => {
    expect(paramsForMode('task', 0.37, 0)).toEqual({
      ringSpeed: 0.8,
      ringPulse: 0.2,
      particleFlow: 0.5,
      particleSize: 0.04,
      progressArc: 0.37,
      glowIntensity: 0.9,
      globeOpacity: 0.5,
    })
  })

  it('is deterministic across calls', () => {
    for (const mode of modes) {
      expect(paramsForMode(mode, 0.5, 0.5)).toEqual(paramsForMode(mode, 0.5, 0.5))
    }
  })

  it('dataIntensity does not currently affect params (kept for signature stability)', () => {
    expect(paramsForMode('data', 0, 0.1)).toEqual(paramsForMode('data', 0, 0.9))
    expect(paramsForMode('idle', 0.3, 0)).toEqual(paramsForMode('idle', 0.3, 1))
  })
})
