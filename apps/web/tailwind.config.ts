import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        jarvis: {
          bg: '#020617',
          panel: 'rgba(8, 25, 45, 0.55)',
          cyan: '#22d3ee',
          blue: '#38bdf8',
          glow: '#67e8f9',
          dim: '#0ea5e9',
        },
      },
      fontFamily: {
        display: ['Rajdhani', 'Orbitron', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'Consolas', 'monospace'],
      },
      boxShadow: {
        neon: '0 0 12px rgba(34,211,238,0.45), 0 0 40px rgba(34,211,238,0.15)',
        'neon-sm': '0 0 6px rgba(34,211,238,0.4)',
      },
    },
  },
  plugins: [],
} satisfies Config
