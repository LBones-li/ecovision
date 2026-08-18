/**
 * 类别分布柱状图（数据概览，原型 .catBar）：4 根固定色圆角柱 + 柱顶数值 +
 * 最高柱橙辉光 + hover tooltip + 聚焦（非聚焦柱变暗）。
 */

import { useEffect, useRef, useState } from 'react'

export interface CatBarDatum {
  class_name: string
  count: number
}

const DEFAULT_COLORS: Record<string, string> = {
  'recyclable waste': '#3DDC84',
  'kitchen waste': '#F5B841',
  'hazardous waste': '#FF4D4F',
  'other waste': '#4C8DFF',
}

interface CatBarChartProps {
  data: CatBarDatum[]
  colors?: Record<string, string>
  /** 聚焦类别（null 取消） */
  focusKey?: string | null
  onFocus?: (key: string | null) => void
  height?: number
}

interface Tooltip {
  x: number
  y: number
  name: string
  count: number
}

export default function CatBarChart({ data, colors = DEFAULT_COLORS, focusKey, onFocus, height = 212 }: CatBarChartProps) {
  const ref = useRef<HTMLCanvasElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const [tooltip, setTooltip] = useState<Tooltip | null>(null)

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

    if (!data.length) return
    const max = Math.max(...data.map((d) => d.count), 1)
    const padL = 20
    const padR = 20
    const padT = 26
    const padB = 34
    const slot = (width - padL - padR) / data.length
    const barW = Math.min(slot * 0.56, 64)
    const innerH = height - padT - padB

    data.forEach((d, i) => {
      const color = colors[d.class_name] ?? '#8A8A93'
      const barH = (d.count / max) * innerH
      const x = padL + slot * i + (slot - barW) / 2
      const y = padT + innerH - barH
      const isFocus = focusKey != null && focusKey !== d.class_name
      const isMax = d.count === max
      ctx.globalAlpha = isFocus ? 0.25 : 1
      // 最高柱橙辉光
      if (isMax) {
        ctx.shadowColor = 'rgba(232,84,47,.45)'
        ctx.shadowBlur = 12
      }
      // 圆角柱
      const r = Math.min(6, barW / 2)
      ctx.fillStyle = color
      ctx.beginPath()
      ctx.roundRect(x, y, barW, barH, [r, r, 0, 0])
      ctx.fill()
      ctx.shadowBlur = 0
      // 柱顶数值
      ctx.globalAlpha = isFocus ? 0.25 : 1
      ctx.fillStyle = 'var(--colorTextSecondary, #b8b8c0)'
      ctx.font = '11px sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText(String(d.count), x + barW / 2, y - 6)
      // 底部类别名
      const name = d.class_name.replace(' waste', '')
      ctx.fillStyle = 'var(--colorTextTertiary, #8a8a93)'
      ctx.fillText(name, x + barW / 2, height - padB + 16)
      ctx.globalAlpha = 1
    })
  }, [data, colors, focusKey, height])

  const onMove = (e: React.MouseEvent) => {
    const canvas = ref.current
    const wrap = wrapRef.current
    if (!canvas || !wrap || !data.length) return
    const rect = canvas.getBoundingClientRect()
    const x = e.clientX - rect.left
    const slot = (rect.width - 40) / data.length
    const idx = Math.floor((x - 20) / slot)
    if (idx < 0 || idx >= data.length) {
      setTooltip(null)
      return
    }
    const d = data[idx]
    setTooltip({ x, y: e.clientY - rect.top, name: d.class_name, count: d.count })
  }

  return (
    <div ref={wrapRef} style={{ position: 'relative', height }} onMouseMove={onMove} onMouseLeave={() => setTooltip(null)}>
      <canvas ref={ref} style={{ width: '100%', height: '100%', cursor: 'pointer' }} onClick={() => onFocus?.(tooltip?.name ?? null)} />
      {tooltip && (
        <div
          style={{
            position: 'absolute',
            left: Math.min(tooltip.x + 12, (wrapRef.current?.clientWidth ?? 200) - 120),
            top: tooltip.y - 12,
            background: 'var(--colorBgElevated, #232329)',
            border: '1px solid var(--colorBorder, rgba(255,255,255,.12))',
            color: 'var(--colorText, #F5F5F7)',
            borderRadius: 8,
            padding: '6px 10px',
            fontSize: 12,
            pointerEvents: 'none',
            whiteSpace: 'nowrap',
            zIndex: 5,
          }}
        >
          <div>{tooltip.name}</div>
          <b>{tooltip.count}</b>
        </div>
      )}
    </div>
  )
}
