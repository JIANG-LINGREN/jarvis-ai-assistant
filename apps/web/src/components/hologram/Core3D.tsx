import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { useHologramStore } from '../../stores/hologram'
import { useMorph } from './useMorph'

const GLOBE_R = 1.6
const RING_R = 2.6
const PARTICLE_COUNT = 900

function makeParticlePositions(): Float32Array {
  // 粒子沿大圆环分布，形成数据流轨迹
  const pos = new Float32Array(PARTICLE_COUNT * 3)
  for (let i = 0; i < PARTICLE_COUNT; i++) {
    const t = (i / PARTICLE_COUNT) * Math.PI * 2
    const r = RING_R * (0.82 + (i % 3) * 0.18)
    pos[i * 3] = Math.cos(t) * r
    pos[i * 3 + 1] = Math.sin(t * 0.3) * 0.55
    pos[i * 3 + 2] = Math.sin(t) * r
  }
  return pos
}

export default function Core3D() {
  const mode = useHologramStore((s) => s.mode)
  const progress = useHologramStore((s) => s.progress)
  const dataIntensity = useHologramStore((s) => s.dataIntensity)
  const params = useMorph(mode, progress, dataIntensity)

  const globeRef = useRef<THREE.Mesh>(null)
  const ring1Ref = useRef<THREE.Mesh>(null)
  const ring2Ref = useRef<THREE.Mesh>(null)
  const particlesRef = useRef<THREE.Points>(null)
  const arcRef = useRef<THREE.Mesh>(null)

  const particlePositions = useMemo(makeParticlePositions, [])
  // 手动构建 geometry，规避 R3F v9 bufferAttribute args 的类型怪癖（严格 TS 下可能报错）
  const particleGeometry = useMemo(() => {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(particlePositions, 3))
    return g
  }, [particlePositions])

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime()
    const mat = globeRef.current?.material as THREE.MeshBasicMaterial | undefined
    if (mat) {
      mat.opacity = params.globeOpacity
      mat.color.setHex(params.glowIntensity > 1.2 ? 0x67e8f9 : 0x22d3ee)
    }
    if (ring1Ref.current) {
      ring1Ref.current.rotation.z = t * params.ringSpeed * 0.4
      ring1Ref.current.scale.setScalar(1 + Math.sin(t * 3) * 0.03 * params.ringPulse)
    }
    if (ring2Ref.current) {
      ring2Ref.current.rotation.x = t * params.ringSpeed * 0.28
      ring2Ref.current.scale.setScalar(1 + Math.cos(t * 2.4) * 0.03 * params.ringPulse)
    }
    if (particlesRef.current) {
      particlesRef.current.rotation.y = t * params.particleFlow * 0.6
      const pm = particlesRef.current.material as THREE.PointsMaterial
      pm.size = params.particleSize * (1 + params.particleFlow * 0.5)
      pm.opacity = 0.4 + params.particleFlow * 0.55
    }
    if (arcRef.current) {
      arcRef.current.rotation.z = t * 0.2
    }
  })

  return (
    <group>
      {/* 地球：线框球 + 表面光点 */}
      <mesh ref={globeRef}>
        <icosahedronGeometry args={[GLOBE_R, 2]} />
        <meshBasicMaterial wireframe color="#22d3ee" transparent opacity={0.9} />
      </mesh>
      <points>
        <sphereGeometry args={[GLOBE_R * 1.02, 24, 12]} />
        <pointsMaterial color="#a5f3fc" size={0.035} sizeAttenuation transparent opacity={0.85} />
      </points>
      {/* 能量环 x2 */}
      <mesh ref={ring1Ref} rotation={[Math.PI / 2.4, 0, 0]}>
        <torusGeometry args={[RING_R, 0.018, 8, 128]} />
        <meshBasicMaterial color="#38bdf8" transparent opacity={0.85} />
      </mesh>
      <mesh ref={ring2Ref} rotation={[Math.PI / 3.2, 0.4, 0]}>
        <torusGeometry args={[RING_R * 0.82, 0.012, 8, 128]} />
        <meshBasicMaterial color="#22d3ee" transparent opacity={0.6} />
      </mesh>
      {/* 数据流粒子 */}
      <points ref={particlesRef} geometry={particleGeometry}>
        <pointsMaterial color="#67e8f9" size={0.045} sizeAttenuation transparent opacity={0.5} />
      </points>
      {/* 进度弧（任务模式）：按进度生成弧线几何，进度为 0 时不渲染 */}
      <mesh ref={arcRef} rotation={[0, 0, 0]} visible={params.progressArc > 0}>
        <torusGeometry args={[RING_R * 1.18, 0.03, 8, 64, Math.max(params.progressArc, 0.001) * Math.PI * 2]} />
        <meshBasicMaterial color="#a5f3fc" transparent opacity={0.95} />
      </mesh>
    </group>
  )
}
