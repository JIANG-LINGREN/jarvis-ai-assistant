import { Canvas } from '@react-three/fiber'
import Core3D from './Core3D'

export default function HologramStage() {
  const dpr = typeof window !== 'undefined' ? Math.min(window.devicePixelRatio, 1.75) : 1
  return (
    <div className="relative h-full w-full" data-testid="hologram-stage">
      <Canvas dpr={dpr} camera={{ position: [0, 1.2, 5.4], fov: 50 }} gl={{ antialias: true, powerPreference: 'high-performance' }}>
        <ambientLight intensity={0.4} />
        <pointLight position={[4, 5, 4]} intensity={30} color="#22d3ee" />
        <Core3D />
      </Canvas>
      {/* 底部全息台座辉光 */}
      <div className="pointer-events-none absolute bottom-6 left-1/2 h-10 w-56 -translate-x-1/2 rounded-full bg-jarvis-cyan/20 blur-2xl" />
    </div>
  )
}
