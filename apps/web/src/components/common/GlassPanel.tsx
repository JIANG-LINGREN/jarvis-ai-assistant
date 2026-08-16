import type { ReactNode } from 'react'

export default function GlassPanel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={`relative rounded-xl border border-jarvis-cyan/40 bg-jarvis-panel backdrop-blur-md shadow-neon-sm ${className}`}
    >
      <span className="absolute -top-px -left-px h-3 w-3 border-t-2 border-l-2 border-jarvis-glow" aria-hidden />
      <span className="absolute -bottom-px -right-px h-3 w-3 border-b-2 border-r-2 border-jarvis-glow" aria-hidden />
      {children}
    </div>
  )
}
