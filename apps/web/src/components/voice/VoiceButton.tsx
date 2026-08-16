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

  // 波形随 3D 状态联动：JARVIS 说话 → 波形活跃
  useEffect(() => {
    if (speaking) useHologramStore.getState().setMode('speaking')
  }, [speaking])

  if (!supported) return null // 降级：直接隐藏语音入口

  return (
    <div className="relative flex items-center gap-2">
      {listening && (
        <div className="absolute bottom-full left-0 mb-2 w-48">
          <Waveform active />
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
