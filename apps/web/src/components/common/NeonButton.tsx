import type { ButtonHTMLAttributes } from 'react'

export default function NeonButton({ className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      className={`rounded-lg border border-jarvis-cyan/60 px-4 py-2 font-display tracking-widest text-jarvis-glow
        transition-all hover:bg-jarvis-cyan/10 hover:shadow-neon active:scale-[0.98]
        disabled:opacity-40 disabled:pointer-events-none ${className}`}
      {...props}
    />
  )
}
