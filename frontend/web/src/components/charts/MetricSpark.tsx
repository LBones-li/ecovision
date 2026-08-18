import { useEffect, useRef } from 'react'

interface MetricSparkProps {
  /** 趋势数据点（数量或百分比） */
  data: number[]
  /** 线条颜色（hex） */
  color: string
  height?: number
}

/** 迷你趋势线（Canvas 自绘，对齐原型 .spark，DPR 高清） */
export default function MetricSpark({ data, color, height = 44 }: MetricSparkProps) {
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    const width = canvas.clientWidth
    canvas.width = width * dpr
    canvas.height = height * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)

    ctx.clearRect(0, 0, width, height)
    if (!data || data.length < 2) return

    const max = Math.max(...data, 1)
    const min = Math.min(...data, 0)
    const range = max - min || 1
    const pad = 3
    const stepX = (width - pad * 2) / (data.length - 1)

    // 面积渐变
    ctx.beginPath()
    data.forEach((v, i) => {
      const x = pad + i * stepX
      const y = pad + (1 - (v - min) / range) * (height - pad * 2)
      if (i === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    const grad = ctx.createLinearGradient(0, 0, 0, height)
    grad.addColorStop(0, `${color}55`)
    grad.addColorStop(1, `${color}05`)
    ctx.lineTo(width - pad, height)
    ctx.lineTo(pad, height)
    ctx.closePath()
    ctx.fillStyle = grad
    ctx.fill()

    // 折线
    ctx.beginPath()
    data.forEach((v, i) => {
      const x = pad + i * stepX
      const y = pad + (1 - (v - min) / range) * (height - pad * 2)
      if (i === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    ctx.strokeStyle = color
    ctx.lineWidth = 1.5
    ctx.lineJoin = 'round'
    ctx.lineCap = 'round'
    ctx.stroke()
  }, [data, color, height])

  return <canvas ref={ref} className="spark" style={{ width: '100%', height, display: 'block' }} />
}
