/**
 * 热力图（数据概览，原型 .heatmap）：通用 rows × cols 网格，值→主色渐变圆角格 + hover tooltip。
 */

import { useEffect, useRef, useState } from 'react'

export interface HeatmapRow {
  label: string
  values: number[]
}

interface HeatmapChartProps {
  rows: HeatmapRow[]
  colLabels?: string[]
  color?: string
  height?: number
}

interface Tip {
  x: number
  y: number
  label: string
  value: number
}

export default function HeatmapChart({ rows, colLabels = [], color = '#4C8DFF', height = 140 }: HeatmapChartProps) {
  const ref = useRef<HTMLCanvasElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const [tip, setTip] = useState<Tip | null>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    const width = canvas.clientWidth || 400
    canvas.width = width * dpr
    canvas.height = height * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)
    ctx.clearRect(0, 0, width, height)

    const nRows = rows.length
    if (!nRows) return
    const nCols = Math.max(...rows.map((r) => r.values.length), 1)
    const max = Math.max(...rows.flatMap((r) => r.values), 1)
    const padL = 64
    const padR = 8
    const padT = 8
    const padB = 22
    const cellW = Math.min((width - padL - padR) / nCols, 26)
    const cellH = (height - padT - padB) / nRows

    rows.forEach((row, ri) => {
      const y = padT + ri * cellH
      // 行标签
      ctx.fillStyle = 'var(--colorTextTertiary, #8a8a93)'
      ctx.font = '11px sans-serif'
      ctx.textAlign = 'right'
      ctx.fillText(row.label, padL - 8, y + cellH / 2 + 4)
      row.values.slice(0, nCols).forEach((v, ci) => {
        const x = padL + ci * cellW
        const t = max ? v / max : 0
        // 灰 → 主色渐变
        const mix = Math.round(t ** 0.8 * 0.85 * 255)
        const c = mixColor('#26262C', color, mix)
        ctx.fillStyle = c
        ctx.beginPath()
        ctx.roundRect(x + 1, y + 1, Math.max(cellW - 2, 4), cellH - 2, 4)
        ctx.fill()
      })
    })

    // x 轴标签
    colLabels.forEach((label, i) => {
      ctx.fillStyle = 'var(--colorTextTertiary, #8a8a93)'
      ctx.font = '10px sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText(label, padL + i * cellW + cellW / 2, height - padB + 16)
    })
  }, [rows, colLabels, color, height])

  function mixColor(base: string, target: string, amount: number): string {
    const a = hex(base)
    const b = hex(target)
    const mix = (x: number, y: number) => Math.round(x + (y - x) * (amount / 255))
    return `rgb(${mix(a[0], b[0])},${mix(a[1], b[1])},${mix(a[2], b[2])})`
  }
  function hex(c: string): [number, number, number] {
    const m = c.replace('#', '')
    const n = m.length === 3 ? m.split('').map((x) => x + x).join('') : m
    return [parseInt(n.slice(0, 2), 16), parseInt(n.slice(2, 4), 16), parseInt(n.slice(4, 6), 16)]
  }

  const onMove = (e: React.MouseEvent) => {
    const canvas = ref.current
    if (!canvas || !rows.length) return
    const rect = canvas.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    const nCols = Math.max(...rows.map((r) => r.values.length), 1)
    const cellW = Math.min((rect.width - 72) / nCols, 26)
    const cellH = (rect.height - 30) / rows.length
    const ci = Math.floor((x - 64) / cellW)
    const ri = Math.floor((y - 8) / cellH)
    if (ri < 0 || ri >= rows.length || ci < 0 || ci >= nCols) {
      setTip(null)
      return
    }
    const row = rows[ri]
    setTip({ x, y, label: row.label, value: row.values[ci] ?? 0 })
  }

  return (
    <div ref={wrapRef} style={{ position: 'relative', height }} onMouseMove={onMove} onMouseLeave={() => setTip(null)}>
      <canvas ref={ref} style={{ width: '100%', height: '100%' }} />
      {tip && (
        <div
          style={{
            position: 'absolute',
            left: Math.min(tip.x + 12, (wrapRef.current?.clientWidth ?? 200) - 100),
            top: tip.y - 12,
            background: 'var(--colorBgElevated, #232329)',
            border: '1px solid var(--colorBorder, rgba(255,255,255,.12))',
            color: 'var(--colorText, #F5F5F7)',
            borderRadius: 8,
            padding: '6px 10px',
            fontSize: 12,
            pointerEvents: 'none',
            zIndex: 5,
          }}
        >
          {tip.label}: <b>{tip.value}</b>
        </div>
      )}
    </div>
  )
}
