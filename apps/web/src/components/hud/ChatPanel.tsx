import { useCallback, useEffect, useRef, useState } from 'react'
import GlassPanel from '../common/GlassPanel'
import NeonButton from '../common/NeonButton'
import MessageBubble from './MessageBubble'
import VoiceButton from '../voice/VoiceButton'
import { useVoiceReply } from '../voice/useVoiceReply'
import { useChatStore } from '../../stores/chat'

export default function ChatPanel() {
  const { messages, streaming, send, initSession } = useChatStore()
  const [input, setInput] = useState('')
  const [voiceReply, setVoiceReply] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')?.content
  // 流式期间 streaming=true → enabled=false 不播报；done 后 streaming=false 播报最终文本
  useVoiceReply(voiceReply && !streaming, lastAssistant)

  // C1: 稳定引用（setInput 恒定），防止 VoiceButton 的 [transcript, onResult] effect
  // 因内联箭头每次重渲染都换新引用而反复回注陈旧 transcript（语音使用后键盘输入失效）
  const onResult = useCallback((text: string) => setInput(text), [])

  useEffect(() => {
    void initSession()
  }, [initSession])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  const submit = () => {
    const text = input.trim()
    if (!text || streaming) return
    setInput('')
    void send(text)
  }

  return (
    <GlassPanel className="flex h-full flex-col" >
      <div className="border-b border-jarvis-cyan/20 px-4 py-2">
        <span className="text-xs tracking-[0.3em] text-jarvis-glow">对话通道 // CHAT</span>
      </div>
      <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto p-4" data-testid="chat-scroll">
        {messages.length === 0 && (
          <p className="text-center text-xs text-slate-400 breathe">
            唤醒贾维斯，或直接输入指令…（语音唤醒词：贾维斯）
          </p>
        )}
        {messages.map((m) => (
          <MessageBubble key={m.id} message={m} />
        ))}
      </div>
      <div className="flex items-center justify-between border-t border-jarvis-cyan/20 px-3 py-1">
        <label className="flex items-center gap-1 text-[10px] text-slate-400">
          <input type="checkbox" checked={voiceReply} onChange={(e) => setVoiceReply(e.target.checked)} className="accent-cyan-400" />
          回复语音播报
        </label>
        <span className="text-[10px] text-slate-500">降级说明：浏览器不支持语音时相关功能自动降级</span>
      </div>
      <div className="flex items-center gap-2 border-t border-jarvis-cyan/20 p-3">
        <VoiceButton onResult={onResult} />
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && submit()}
          placeholder={streaming ? '贾维斯正在处理…' : '输入消息或点击麦克风…'}
          disabled={streaming}
          className="flex-1 rounded-lg border border-jarvis-cyan/40 bg-slate-950/60 px-3 py-2 text-sm
            outline-none focus:border-jarvis-glow focus:shadow-neon-sm disabled:opacity-50"
        />
        <NeonButton onClick={submit} disabled={streaming || !input.trim()}>发送</NeonButton>
      </div>
    </GlassPanel>
  )
}
