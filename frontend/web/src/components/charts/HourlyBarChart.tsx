import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { theme as antdTheme } from 'antd'

export interface HourSlot {
  hour: number
  counts: Record<string, number>
}

interface HourlyBarChartProps {
  /** 今日逐小时四类数据 */
  data: HourSlot[]
  /** 类别色映射（class_name → hex） */
  colors: Record<string, string>
  /** 当前小时（0-23），用于高亮 */
  currentHour: number
}

interface TooltipState {
  x: number
  y: number
  hour: number
  counts: Record<string, number>
  total: number
}

const HOURS = Array.from({ length: 24 }, (_, i) => i)

/** 今日四类柱状图（Canvas 自绘，当前小时橙高亮 + 悬停 tooltip，对齐原型） */
export default function HourlyBarChart({ data, colors, currentHour }: HourlyBarChartProps) {
  const { t } = useTranslation()
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [tooltip, setTooltip] = useState<TooltipState | null>(null)
  const { token } = antdTheme.useToken()

  useEffect(() => {
    const wrap = wrapRef.current
    const canvas = canvasRef.current
    if (!wrap || !canvas) return
    const dpr = window.devicePixelRatio || 1
    const width = wrap.clientWidth
    const height = wrap.clientHeight || 200
    canvas.width = width * dpr
    canvas.height = height * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.scale(dpr, dpr)
    ctx.clearRect(0, 0, width, height)

    const padL = 36
    const padR = 8
    const padT = 10
    const padB = 22
    const slot = (width - padL - padR) / 24
    const maxVal = Math.max(1, ...data.flatMap((d) => Object.values(d.counts).map(Number)))
    const innerH = height - padT - padB

    // Y 轴网格（5 条）
    ctx.font = '10px sans-serif'
    ctx.fillStyle = token.colorTextSecondary
    for (let g = 0; g <= 4; g++) {
      const y = padT + (innerH / 4) * g
      ctx.strokeStyle = token.colorBorder
      ctx.beginPath()
      ctx.moveTo(padL, y)
      ctx.lineTo(width - padR, y)
      ctx.stroke()
      ctx.fillText(`${Math.round(maxVal - (maxVal / 4) * g)}`, 4, y + 3)
    }
    // X 轴刻度
    for (const h of [0, 6, 12, 18, 24]) {
      const x = padL + (h / 24) * (width - padL - padR)
      ctx.fillText(`${String(h).padStart(2, '0')}`, x - 6, height - 6)
    }

    // 柱
    HOURS.forEach((h) => {
      const entry = data.find((d) => d.hour === h)
      const counts = entry?.counts ?? {}
      const x = padL + h * slot + 2
      const barW = slot - 4
      const total = Object.values(counts).reduce((a, b) => a + b, 0)
      const isCurrent = h === currentHour
      const isPast = h < currentHour

      let yCursor = padT + innerH
      for (const [cls, cnt] of Object.entries(counts)) {
        const barH = (cnt / maxVal) * innerH
        yCursor -= barH
        // 当前小时用类别色堆叠；过去/未来灰阶
        const fill = isCurrent ? (colors[cls] ?? '#8A8A93') : isPast ? 'rgba(138,138,147,.5)' : 'rgba(138,138,147,.26)'
        ctx.fillStyle = fill
        ctx.fillRect(x, yCursor, barW, barH)
      }

      // 当前小时橙色描边辉光
      if (isCurrent && total > 0) {
        ctx.strokeStyle = 'rgba(232,84,47,.7)'
        ctx.lineWidth = 1.5
        ctx.shadowColor = 'rgba(232,84,47,.5)'
        ctx.shadowBlur = 12
        ctx.strokeRect(x, padT, barW, innerH)
        ctx.shadowBlur = 0
      } else if (isCurrent) {
        ctx.fillStyle = 'rgba(232,84,47,.4)'
        ctx.fillRect(x, padT + innerH - 2, barW, 2)
      }
    })
  }, [data, colors, currentHour, token])

  const onMove = (e: React.MouseEvent) => {
    const wrap = wrapRef.current
    const canvas = canvasRef.current
    if (!wrap || !canvas) return
    const rect = canvas.getBoundingClientRect()
    const x = e.clientX - rect.left
    const padL = 36
    const padR = 8
    const slot = (rect.width - padL - padR) / 24
    const h = Math.floor((x - padL) / slot)
    if (h < 0 || h > 23) {
      setTooltip(null)
      return
    }
    const entry = data.find((d) => d.hour === h)
    const counts = entry?.counts ?? {}
    const total = Object.values(counts).reduce((a, b) => a + b, 0)
    setTooltip({
      x: e.clientX - rect.left,
      y: e.clientY - rect.top,
      hour: h,
      counts,
      total,
    })
  }

  return (
    <div className="chart-wrap" ref={wrapRef} style={{ position: 'relative', height: 200 }} onMouseMove={onMove} onMouseLeave={() => setTooltip(null)}>
      <canvas ref={canvasRef} style={{ width: '100%', height: '100%' }} />
      {tooltip && (
        <div
          className="chart-tooltip"
          style={{
            position: 'absolute',
            left: Math.min(tooltip.x + 12, (wrapRef.current?.clientWidth ?? 200) - 120),
            top: tooltip.y - 10,
            background: token.colorBgElevated,
            border: `1px solid ${token.colorBorder}`,
            borderRadius: 8,
            padding: '8px 10px',
            fontSize: 12,
            color: token.colorText,
            pointerEvents: 'none',
            whiteSpace: 'nowrap',
            zIndex: 5,
          }}
        >
          <div style={{ fontWeight: 700, marginBottom: 4 }}>{String(tooltip.hour).padStart(2, '0')}:00{String(tooltip.hour) === String(currentHour) ? ` · ${t('home.hourly.current')}` : ''}</div>
          {Object.entries(tooltip.counts).map(([cls, cnt]) => (
            <div key={cls} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <i style={{ width: 8, height: 8, borderRadius: 2, background: colors[cls] ?? '#8A8A93', display: 'inline-block' }} />
              <span>{cls}</span>
              <b style={{ marginLeft: 'auto', paddingLeft: 12 }}>{cnt}</b>
            </div>
          ))}
          <div style={{ borderTop: `1px solid ${token.colorBorder}`, marginTop: 4, paddingTop: 4, display: 'flex', justifyContent: 'space-between' }}>
            <span>{t('home.hourly.total')}</span>
            <b>{tooltip.total}</b>
          </div>
        </div>
      )}
    </div>
  )
}
