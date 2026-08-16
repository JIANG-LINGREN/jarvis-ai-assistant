import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import GlassPanel from '../components/common/GlassPanel'
import NeonButton from '../components/common/NeonButton'
import { useAuthStore } from '../stores/auth'

export default function Login() {
  // 不预填任何账号凭据：demo 账号仅存在于开发 seed，生产界面不暴露公开已知凭据
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const login = useAuthStore((s) => s.login)
  const navigate = useNavigate()

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(email, password)
      navigate('/')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center scanlines">
      <GlassPanel className="w-full max-w-md p-8 breathe">
        <div className="mb-8 text-center">
          <h1 className="font-display text-3xl font-bold tracking-[0.3em] text-jarvis-glow">J.A.R.V.I.S</h1>
          <p className="mt-2 text-xs tracking-[0.4em] text-jarvis-blue">企业级智能助手 · 核心垂直切片</p>
        </div>
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs tracking-widest text-jarvis-cyan">账户</label>
            <input
              className="w-full rounded-lg border border-jarvis-cyan/40 bg-slate-950/60 px-3 py-2 outline-none
                focus:border-jarvis-glow focus:shadow-neon-sm"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs tracking-widest text-jarvis-cyan">密码</label>
            <input
              type="password"
              className="w-full rounded-lg border border-jarvis-cyan/40 bg-slate-950/60 px-3 py-2 outline-none
                focus:border-jarvis-glow focus:shadow-neon-sm"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
            />
          </div>
          {error && <p className="text-sm text-red-400">{error}</p>}
          <NeonButton type="submit" disabled={busy} className="w-full">
            {busy ? '正在建立连接…' : '接 入 系 统'}
          </NeonButton>
        </form>
      </GlassPanel>
    </div>
  )
}
