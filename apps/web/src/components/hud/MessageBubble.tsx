import type { ChatMessage } from '../../stores/chat'
import GlassPanel from '../common/GlassPanel'

export default function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user'
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <GlassPanel className={`max-w-[85%] px-4 py-2 ${isUser ? 'bg-jarvis-cyan/5' : ''}`}>
        <div className={`text-xs tracking-widest ${isUser ? 'text-right text-jarvis-cyan' : 'text-jarvis-blue'}`}>
          {isUser ? 'YOU' : 'JARVIS'}
        </div>
        <p className="whitespace-pre-wrap text-sm text-slate-100">{message.content}</p>
        {message.citations && message.citations.length > 0 && (
          <div className="mt-2 border-t border-jarvis-cyan/30 pt-2">
            <div className="text-[10px] tracking-widest text-jarvis-glow">引用来源</div>
            {message.citations.map((c, i) => (
              <div key={i} className="mt-1 text-xs text-slate-300">
                <span className="text-jarvis-cyan">▸ {c.document_title}</span> {c.snippet.slice(0, 60)}…
              </div>
            ))}
          </div>
        )}
      </GlassPanel>
    </div>
  )
}
