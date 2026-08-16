import { useChatStore } from '../../stores/chat'
import GlassPanel from '../common/GlassPanel'

export default function ContextCards() {
  const messages = useChatStore((s) => s.messages)
  const last = [...messages].reverse().find((m) => m.role === 'assistant')

  return (
    <div className="flex h-full flex-col gap-3">
      <GlassPanel className="p-3">
        <div className="text-[10px] tracking-[0.3em] text-jarvis-blue">当前任务 // TASK</div>
        <p className="mt-1 text-xs text-slate-300">{(last && last.content.slice(0, 80)) || '空闲中 — 等待指令'}</p>
      </GlassPanel>
      <GlassPanel className="flex-1 p-3">
        <div className="text-[10px] tracking-[0.3em] text-jarvis-blue">上下文数据 // DATA</div>
        <div className="mt-2 space-y-2" data-testid="context-data">
          <p className="text-[11px] text-slate-400">数据可视化将在此呈现（M4-6 接入）</p>
        </div>
      </GlassPanel>
    </div>
  )
}
