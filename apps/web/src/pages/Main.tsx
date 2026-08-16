import { useEffect } from 'react'
import ChatPanel from '../components/hud/ChatPanel'
import ContextCards from '../components/hud/ContextCards'
import StatusBar from '../components/hud/StatusBar'
import HologramStage from '../components/hologram/HologramStage'

export default function Main() {
  useEffect(() => {
    const onLogout = () => window.location.href = '/login'
    window.addEventListener('jarvis:logout', onLogout)
    return () => window.removeEventListener('jarvis:logout', onLogout)
  }, [])

  return (
    <div className="scanlines flex h-screen flex-col overflow-hidden">
      <StatusBar />
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(280px,30%)_1fr_minmax(220px,22%)] gap-3 p-3">
        {/* 左侧：对话面板（可收起） */}
        <div className="min-h-0">
          <ChatPanel />
        </div>
        {/* 中央：3D 全息核心 */}
        <div className="relative min-h-0">
          <HologramStage />
          {/* 核心状态标签 */}
          <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 text-[10px] tracking-[0.4em] text-jarvis-cyan/70">
            HOLOGRAPHIC CORE // 全息核心
          </div>
        </div>
        {/* 右侧：上下文卡片 */}
        <div className="min-h-0">
          <ContextCards />
        </div>
      </div>
    </div>
  )
}
