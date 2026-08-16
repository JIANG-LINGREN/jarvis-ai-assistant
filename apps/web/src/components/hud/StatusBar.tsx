import { useEffect } from 'react'
import { useAuthStore } from '../../stores/auth'
import { useSystemStore } from '../../stores/system'

export default function StatusBar() {
  const { now, apiOnline, notifications, tick } = useSystemStore()
  const user = useAuthStore((s) => s.user)

  useEffect(() => {
    const t = setInterval(tick, 1000)
    void fetch('/api/v1/healthz').then(() => useSystemStore.getState().setApiOnline(true)).catch(() => {})
    return () => clearInterval(t)
  }, [tick])

  const dot = (on: boolean) => (
    <span className={`inline-block h-2 w-2 rounded-full ${on ? 'bg-emerald-400 shadow-neon-sm' : 'bg-red-500'}`} />
  )

  return (
    <div className="flex items-center justify-between border-b border-jarvis-cyan/20 bg-jarvis-panel/60 px-4 py-2 backdrop-blur-md">
      <div className="flex items-center gap-4 text-[11px] tracking-widest text-jarvis-cyan">
        <span className="font-display font-bold text-jarvis-glow">J.A.R.V.I.S</span>
        <span className="flex items-center gap-1">API {dot(apiOnline)}</span>
        {/* /ws/events 为后续切片（连接器框架/工作流引擎）能力，后端尚无 WS 路由；
            显式降范围：不渲染 LINK 指示灯——setWsOnline 无实现，常红圆点只会误导。 */}
        <span className="text-slate-400">WS 规划中</span>
        <span className="hidden text-slate-400 sm:inline">租户：{user?.email.split('@')[1] ?? '—'}</span>
      </div>
      <div className="flex items-center gap-3">
        {notifications.map((n, i) => (
          <span key={i} className="text-[10px] text-jarvis-glow">{n}</span>
        ))}
        <span className="font-mono text-sm text-jarvis-glow">{now}</span>
        <span className="text-[11px] text-slate-400">{user?.display_name} · {user?.role.toUpperCase()}</span>
      </div>
    </div>
  )
}
