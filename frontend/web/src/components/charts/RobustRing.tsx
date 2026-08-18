import { useEffect, useRef } from 'react'
import { theme as antdTheme } from 'antd'

interface RobustRingProps {
  /** 通过率百分比（0-100） */
  value: number
  size?: number
}

/** 鲁棒性小环形（Canvas 自绘，≥90绿/≥80黄/否则红，对齐原型 robustRing） */
export default function RobustRing({ value, size = 96 }: RobustRingProps) {
  const ref = useRef<HTMLCanvasElement>(null)
  const { token } = antdTheme.useToken()

  const color = value >= 90 ? '#3DDC84' : value >= 80 ? '#F5B841' : '#FF4D4F'

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = size * dpr
    canvas.height = size * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)

    const cx = size / 2
    const cy = size / 2
    const radius = size / 2 - 7
    const thickness = 10

    let progress = 0
    const draw = () => {
      ctx.clearRect(0, 0, size, size)
      // 轨道
      ctx.beginPath()
      ctx.arc(cx, cy, radius, 0, Math.PI * 2)
      ctx.strokeStyle = token.colorFillSecondary
      ctx.lineWidth = thickness
      ctx.stroke()
      // 进度弧
      ctx.beginPath()
      ctx.arc(cx, cy, radius, -Math.PI / 2, -Math.PI / 2 + (progress / 100) * Math.PI * 2)
      ctx.strokeStyle = color
      ctx.lineWidth = thickness
      ctx.lineCap = 'round'
      ctx.stroke()
      if (progress < value) {
        progress = Math.min(value, progress + 4)
        requestAnimationFrame(draw)
      }
    }
    requestAnimationFrame(draw)
  }, [value, color, size, token])

  return (
    <div style={{ position: 'relative', width: size, height: size }}>
      <canvas ref={ref} style={{ width: size, height: size }} />
      <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', pointerEvents: 'none' }}>
        <b style={{ fontSize: 20, fontWeight: 700 }}>{Math.round(value)}%</b>
      </div>
    </div>
  )
}
