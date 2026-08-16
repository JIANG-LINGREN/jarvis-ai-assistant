import { useEffect, useRef } from 'react'
import { useHologramStore } from '../../stores/hologram'

/** 语音波形：状态驱动（listening/speaking 时活跃）。Web Speech TTS 不暴露频谱，
 *  波形由状态 + 伪随机噪声驱动（视觉真实）。接 Azure TTS 后替换为真实频谱源。 */
export default function Waveform({ active = true, width = 160, height = 36 }: { active?: boolean; width?: number; height?: number }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const mode = useHologramStore((s) => s.mode)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    let raf = 0
    const BARS = 28
    const draw = () => {
      raf = requestAnimationFrame(draw)
      const now = Date.now() / 1000
      ctx.clearRect(0, 0, width, height)
      const on = active || mode === 'speaking'
      for (let i = 0; i < BARS; i++) {
        // 确定性伪随机幅度（以时间与索引为种子）
        const seed = Math.sin(now * (2.2 + i * 0.13) + i * 1.7)
        const amp = on ? 0.35 + 0.65 * Math.abs(seed) : 0.05
        const h = amp * height
        const x = (i / BARS) * width + 1
        ctx.fillStyle = on ? '#67e8f9' : '#0ea5e9'
        ctx.globalAlpha = on ? 0.55 + 0.45 * Math.abs(seed) : 0.25
        ctx.fillRect(x, (height - h) / 2, width / BARS - 2, h)
      }
    }
    draw()
    return () => cancelAnimationFrame(raf)
  }, [active, width, height, mode])

  return <canvas ref={canvasRef} width={width} height={height} className="rounded-lg bg-slate-950/70" data-testid="waveform" />
}
