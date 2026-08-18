/**
 * 24 小时分布图（数据概览，原型 .hourly）：
 * stacked = 实时橙 + 上传蓝堆叠柱；realtime/upload = 单色折线；始终画"当前时刻"橙竖虚线。
 */

import { useEffect, useRef } from 'react'

const RT_COLOR = '#E8542F'
const UP_COLOR = '#4C8DFF'

interface HourDistChartProps {
  mode: 'stacked' | 'realtime' | 'upload'
  realtime: number[]
  upload: number[]
  currentHour: number
  height?: number
}

export default function HourDistChart({ mode, realtime, upload, currentHour, height = 172 }: HourDistChartProps) {
  const ref = useRef<HTMLCanvasElement>(null)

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

    const padL = 32
    const padR = 8
    const padT = 12
    const padB = 24
    const slot = (width - padL - padR) / 24
    const innerH = height - padT - padB
    const rt = Array.from({ length: 24 }, (_, i) => realtime[i] ?? 0)
    const up = Array.from({ length: 24 }, (_, i) => upload[i] ?? 0)
    const max = Math.max(...rt, ...up, 1)

    // 网格
    ctx.strokeStyle = 'var(--colorBorder, rgba(255,255,255,.06))'
    ctx.lineWidth = 1
    ctx.font = '10px sans-serif'
    ctx.fillStyle = 'var(--colorTextTertiary, #8a8a93)'
    for (let g = 0; g <= 3; g++) {
      const y = padT + (innerH / 3) * g
      ctx.beginPath()
      ctx.moveTo(padL, y)
      ctx.lineTo(width - padR, y)
      ctx.stroke()
    }

    if (mode === 'stacked') {
      // 堆叠柱
      const barW = Math.max(slot - 3, 4)
      for (let h = 0; h < 24; h++) {
        const x = padL + h * slot + (slot - barW) / 2
        const rtH = (rt[h] / max) * innerH
        const upH = (up[h] / max) * innerH
        if (upH > 0) {
          ctx.fillStyle = UP_COLOR
          ctx.fillRect(x, padT + innerH - upH, barW, upH)
        }
        if (rtH > 0) {
          ctx.fillStyle = RT_COLOR
          ctx.fillRect(x, padT + innerH - upH - rtH, barW, rtH)
        }
      }
    } else {
      // 单色折线
      const values = mode === 'realtime' ? rt : up
      const color = mode === 'realtime' ? RT_COLOR : UP_COLOR
      ctx.strokeStyle = color
      ctx.lineWidth = 2
      ctx.beginPath()
      values.forEach((v, h) => {
        const x = padL + h * slot + slot / 2
        const y = padT + innerH - (v / max) * innerH
        if (h === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
      })
      ctx.stroke()
      // 端点
      values.forEach((v, h) => {
        const x = padL + h * slot + slot / 2
        const y = padT + innerH - (v / max) * innerH
        if (v > 0) {
          ctx.fillStyle = color
          ctx.beginPath()
          ctx.arc(x, y, 2.5, 0, Math.PI * 2)
          ctx.fill()
        }
      })
    }

    // 当前时刻橙竖虚线
    if (currentHour >= 0 && currentHour < 24) {
      const x = padL + currentHour * slot + slot / 2
      ctx.strokeStyle = RT_COLOR
      ctx.setLineDash([4, 4])
      ctx.beginPath()
      ctx.moveTo(x, padT)
      ctx.lineTo(x, padT + innerH)
      ctx.stroke()
      ctx.setLineDash([])
    }

    // x 轴刻度
    ctx.fillStyle = 'var(--colorTextTertiary, #8a8a93)'
    ctx.textAlign = 'center'
    for (const h of [0, 6, 12, 18, 24]) {
      ctx.fillText(String(h).padStart(2, '0'), padL + h * slot, height - 6)
    }
  }, [mode, realtime, upload, currentHour, height])

  return <canvas ref={ref} style={{ width: '100%', height: '100%' }} />
}
