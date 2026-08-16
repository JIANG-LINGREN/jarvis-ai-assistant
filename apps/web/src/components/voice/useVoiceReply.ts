import { useCallback, useEffect } from 'react'
import { useAuthStore } from '../../stores/auth'
import { useSpeech } from './useSpeech'

/** 对话完成时自动播报助手回复（可选开启）。 */
export function useVoiceReply(enabled: boolean, lastAssistantText: string | undefined) {
  const locale = useAuthStore((s) => s.user?.locale ?? 'zh-CN')
  const { supported, speak } = useSpeech(locale)

  const say = useCallback((text: string) => {
    if (!enabled || !supported || !text) return
    speak(text.slice(0, 500), locale)
  }, [enabled, supported, speak, locale])

  // 仅在文本变化且非流式进行中时播报——由调用方控制 enabled
  useEffect(() => {
    if (enabled && lastAssistantText) say(lastAssistantText)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastAssistantText])
}
