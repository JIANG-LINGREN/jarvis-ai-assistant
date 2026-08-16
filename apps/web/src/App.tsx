import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import Admin from './pages/Admin'
import Login from './pages/Login'
import Main from './pages/Main'
import { useAuthStore } from './stores/auth'

export default function App() {
  const { user, initialized, bootstrap } = useAuthStore()

  useEffect(() => {
    void bootstrap()
  }, [bootstrap])

  if (!initialized) {
    return <div className="flex min-h-screen items-center justify-center text-jarvis-cyan breathe">系统初始化中…</div>
  }

  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to="/" replace /> : <Login />} />
      <Route path="/" element={user ? <Main /> : <Navigate to="/login" replace />} />
      <Route path="/admin" element={user?.role === 'admin' ? <Admin /> : <Navigate to="/" replace />} />
    </Routes>
  )
}
