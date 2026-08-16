import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import GlassPanel from '../components/common/GlassPanel'
import NeonButton from '../components/common/NeonButton'
import StatusBar from '../components/hud/StatusBar'
import { useAuthStore } from '../stores/auth'

interface UserRow { id: string; email: string; display_name: string; role: string; is_active: boolean }
interface Stats { sessions_7d: number; messages_7d: number; tokens_7d: number; documents: number; users: number }
interface AuditLog { id: string; action: string; detail: unknown; created_at: string }

export default function Admin() {
  const [users, setUsers] = useState<UserRow[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [logs, setLogs] = useState<AuditLog[]>([])
  const [actionError, setActionError] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const navigate = useNavigate()
  const { user: me } = useAuthStore()

  useEffect(() => {
    void api.get<UserRow[]>('/admin/users').then(setUsers).catch((err) => {
      // 401/403：会话失效或越权，踢回主界面（401 时 client.ts 已派发 jarvis:logout，
      // / 路由会把已登出的用户再重定向到 /login）；其余失败（500/断网）展示错误文案，不打断用户会话
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) navigate('/')
      else setActionError('用户列表加载失败：' + (err as Error).message)
    })
    void api.get<Stats>('/admin/dashboard/stats').then(setStats).catch(() => {})
    void api.get<AuditLog[]>('/admin/logs?limit=20').then(setLogs).catch(() => {})
  }, [navigate])

  const toggleActive = async (u: UserRow) => {
    try {
      setActionError('')
      setBusyId(u.id)
      await api.patch(`/admin/users/${u.id}`, { is_active: !u.is_active })
      setUsers((prev) => prev.map((x) => (x.id === u.id ? { ...x, is_active: !u.is_active } : x)))
    } catch (err) {
      setActionError((err as Error).message)
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="scanlines flex h-screen flex-col">
      <StatusBar />
      <div className="flex-1 overflow-y-auto p-4">
        <div className="mb-4 flex items-center justify-between">
          <h1 className="font-display text-xl tracking-[0.3em] text-jarvis-glow">管理控制台</h1>
          <NeonButton onClick={() => navigate('/')}>← 返回主界面</NeonButton>
        </div>

        {actionError && <p className="mb-3 text-xs text-red-400">{actionError}</p>}

        {stats && (
          <div className="mb-4 grid grid-cols-5 gap-3">
            {[
              ['会话 (7天)', stats.sessions_7d], ['消息 (7天)', stats.messages_7d],
              ['Token 用量', stats.tokens_7d], ['知识库文档', stats.documents], ['用户数', stats.users],
            ].map(([label, value]) => (
              <GlassPanel key={label as string} className="p-3 text-center">
                <div className="text-[10px] tracking-widest text-jarvis-blue">{label}</div>
                <div className="mt-1 font-mono text-2xl text-jarvis-glow">{value as number}</div>
              </GlassPanel>
            ))}
          </div>
        )}

        <div className="grid grid-cols-2 gap-4">
          <GlassPanel className="p-4">
            <h2 className="mb-3 text-sm tracking-[0.3em] text-jarvis-cyan">用户管理</h2>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="text-slate-400">
                  <th className="pb-2">姓名</th><th className="pb-2">邮箱</th><th className="pb-2">角色</th><th className="pb-2">状态</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const self = u.id === me?.id
                  return (
                    <tr key={u.id} className="border-t border-jarvis-cyan/10">
                      <td className="py-2 text-jarvis-glow">{u.display_name}</td>
                      <td className="py-2">{u.email}</td>
                      <td className="py-2">{u.role.toUpperCase()}</td>
                      <td className="py-2">
                        <button
                          onClick={() => void toggleActive(u)}
                          disabled={busyId !== null || self}
                          title={self ? '不能停用自己' : undefined}
                          className="text-jarvis-cyan hover:text-jarvis-glow disabled:opacity-40 disabled:pointer-events-none"
                        >
                          {u.is_active ? '● 启用' : '○ 停用'}
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </GlassPanel>
          <GlassPanel className="p-4">
            <h2 className="mb-3 text-sm tracking-[0.3em] text-jarvis-cyan">审计日志（最近）</h2>
            <ul className="space-y-1 font-mono text-[11px] text-slate-300">
              {logs.map((l) => (
                <li key={l.id} className="flex justify-between gap-2 border-b border-jarvis-cyan/5 pb-1">
                  <span className="text-jarvis-glow">{l.action}</span>
                  <span className="truncate text-slate-500">{JSON.stringify(l.detail ?? {})}</span>
                </li>
              ))}
              {logs.length === 0 && <li className="text-slate-500">暂无日志</li>}
            </ul>
          </GlassPanel>
        </div>
      </div>
    </div>
  )
}
