import { useCallback, useEffect } from 'react'
import { useAuthStore } from '../../stores/auth'
import { useSpeech } from './useSpeech'

/** 对话完成时自动播报助手回复（可选开启）。 */
export function useVoiceReply(enabled: boolean, lastAssistantText: string | undefined) {
  const locale = useAuthStore((s) => s.user?.locale ?? 'zh-CN')
  const { speak } = useSpeech(locale)

  // I1: TTS 能力独立于 ASR 探测——Firefox 类浏览器（有 speechSynthesis、无 SpeechRecognition）
  // 上播报仍可用；speak 内部同样以 'speechSynthesis' in window 守卫。
  const ttsSupported = typeof window !== 'undefined' && 'speechSynthesis' in window

  const say = useCallback((text: string) => {
    if (!enabled || !ttsSupported || !text.trim()) return
    speak(text.slice(0, 500), locale)
  }, [enabled, ttsSupported, speak, locale])

  // C1: 依赖 enabled 而非 lastAssistantText——done（替换 content）与 finally（streaming=false）
  // 在 React 19 自动批处理下合并为一次渲染，done.content === 流式拼接结果时文本不变而 enabled
  // 恰翻 true；enabled 翻 true 时 lastAssistantText 必为最终文本，以此触发唯一一次播报。
  useEffect(() => {
    if (enabled && lastAssistantText) say(lastAssistantText)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled])
}
