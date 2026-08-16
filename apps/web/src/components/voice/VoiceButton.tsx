import { useEffect } from 'react'
import { useAuthStore } from '../../stores/auth'
import { useHologramStore } from '../../stores/hologram'
import { useSpeech } from './useSpeech'
import Waveform from '../hud/Waveform'

export default function VoiceButton({ onResult }: { onResult: (text: string) => void }) {
  const locale = useAuthStore((s) => s.user?.locale ?? 'zh-CN')
  const { supported, listening, speaking, transcript, start, stop, cancel } = useSpeech(locale)

  // 识别结果送达输入框后重置
  useEffect(() => {
    if (transcript) onResult(transcript)
  }, [transcript, onResult])

  // 波形随 3D 状态联动：JARVIS 说话 → 波形活跃。
  // I1: 带守卫的双向同步——speaking 时置位；结束且 mode 仍为 speaking（无人抢占）时恢复 idle，
  // 绝不盲覆盖 task/data 等其他模式。M3-3 接入 speak 后，done→idle 与 speak onstart 的
  // 异步间隙由「仅当 mode 仍为 speaking 才恢复」这一守卫兜底（与 chat store 的 finally 兜底同哲学）。
  useEffect(() => {
    const store = useHologramStore.getState()
    if (speaking) store.setMode('speaking')
    else if (store.mode === 'speaking') store.setMode('idle')
  }, [speaking])

  if (!supported) return null // 降级：直接隐藏语音入口

  return (
    <div className="relative flex items-center gap-2">
      {(listening || speaking) && (
        <div className="absolute bottom-full left-0 mb-2 w-48">
          {/* I2: active 由状态驱动传入，speaking（JARVIS 说话）时波形同样呈现 */}
          <Waveform active={listening || speaking} />
        </div>
      )}
      <button
        type="button"
        onClick={listening ? stop : start}
        onDoubleClick={cancel}
        className={`grid h-9 w-9 place-items-center rounded-full border transition-all
          ${listening ? 'border-red-400 bg-red-400/10 shadow-neon' : 'border-jarvis-cyan/60 hover:shadow-neon-sm'}
          text-jarvis-glow`}
        title={listening ? '双击取消' : '语音输入'}
        aria-label="voice input"
      >
        {listening ? '◉' : '🎙'}
      </button>
    </div>
  )
}
