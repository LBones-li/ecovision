import { useEffect, useRef } from 'react'

interface DonutSegment {
  label: string
  value: number
  color: string
}

interface DonutChartProps {
  segments: DonutSegment[]
  /** 中心大字 */
  centerValue: number
  centerLabel: string
  size?: number
}

/** 环形图（Canvas 自绘，进场扫掠动画，对齐原型 weekRing） */
export default function DonutChart({ segments, centerValue, centerLabel, size = 150 }: DonutChartProps) {
  const ref = useRef<HTMLCanvasElement>(null)
  // 上次数据指纹：值未变化（仅引用变化，如父级每秒 re-render）时跳过扫掠动画，避免圆盘闪动重播
  const prevFingerprint = useRef<string | null>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = size * dpr
    canvas.height = size * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)

    const total = segments.reduce((a, s) => a + s.value, 0) || 1
    const cx = size / 2
    const cy = size / 2
    const radius = size / 2 - 8
    const thickness = 14

    const fingerprint = segments.map((s) => s.value).join(',')
    const dataChanged = fingerprint !== prevFingerprint.current
    prevFingerprint.current = fingerprint
    // 数据真变 → 从 0 扫掠；仅引用变化 → 直接画完整圆
    let progress = dataChanged ? 0 : 1
    const draw = () => {
      ctx.clearRect(0, 0, size, size)
      let start = -Math.PI / 2
      const sweep = progress * Math.PI * 2
      for (const seg of segments) {
        const angle = (seg.value / total) * sweep
        ctx.beginPath()
        ctx.arc(cx, cy, radius, start, start + angle)
        ctx.strokeStyle = seg.color
        ctx.lineWidth = thickness
        ctx.lineCap = 'butt'
        ctx.stroke()
        start += angle
      }
      if (progress < 1) {
        progress = Math.min(1, progress + 0.045)
        requestAnimationFrame(draw)
      }
    }
    requestAnimationFrame(draw)
  }, [segments, size])

  return (
    <div style={{ position: 'relative', width: size, height: size }}>
      <canvas ref={ref} style={{ width: size, height: size }} />
      <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', textAlign: 'center', pointerEvents: 'none' }}>
        <div>
          <div style={{ fontSize: 22, fontWeight: 700, lineHeight: 1.1 }}>{centerValue}</div>
          <div style={{ fontSize: 11, opacity: 0.6, marginTop: 2 }}>{centerLabel}</div>
        </div>
      </div>
    </div>
  )
}
