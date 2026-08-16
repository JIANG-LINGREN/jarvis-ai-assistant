import { useMemo } from 'react'
import type { HologramMode } from '../../stores/hologram'

export interface MorphParams {
  ringSpeed: number // 环旋转速度
  ringPulse: number // 环脉冲强度 0..1
  particleFlow: number // 粒子流速 0..1
  particleSize: number
  progressArc: number // 0..1 进度弧
  glowIntensity: number
  globeOpacity: number // 0..1
}

/** 将模式映射为 3D 参数（确定性函数，便于测试） */
export function paramsForMode(mode: HologramMode, progress: number, dataIntensity: number): MorphParams {
  // dataIntensity 为签名预留，当前不参与参数计算（详见 M2-2 计划）
  void dataIntensity
  switch (mode) {
    case 'speaking':
      return { ringSpeed: 2.2, ringPulse: 0.8, particleFlow: 0.3, particleSize: 0.045,
        progressArc: 0, glowIntensity: 1.4, globeOpacity: 0.85 }
    case 'data':
      return { ringSpeed: 1.4, ringPulse: 0.4, particleFlow: 1, particleSize: 0.06,
        progressArc: 0, glowIntensity: 1.0, globeOpacity: 0.6 }
    case 'task':
      return { ringSpeed: 0.8, ringPulse: 0.2, particleFlow: 0.5, particleSize: 0.04,
        progressArc: progress, glowIntensity: 0.9, globeOpacity: 0.5 }
    default: // idle
      return { ringSpeed: 1, ringPulse: 0.15, particleFlow: 0.15, particleSize: 0.04,
        progressArc: 0, glowIntensity: 1, globeOpacity: 1 }
  }
}

export function useMorph(mode: HologramMode, progress: number, dataIntensity: number): MorphParams {
  return useMemo(() => paramsForMode(mode, progress, dataIntensity), [mode, progress, dataIntensity])
}
