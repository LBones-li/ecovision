import { useEffect, useRef } from 'react'
import { theme as antdTheme } from 'antd'
import { useTranslation } from 'react-i18next'

export interface UploadBox {
  cls: string
  cat: string
  conf: number
  x: number
  y: number
  w: number
  h: number
  material?: string
}

/** 类别固定色（BR-07，与首页一致） */
const CAT_COLORS: Record<string, string> = {
  recyclable: '#3DDC84',
  kitchen: '#F5B841',
  harmful: '#FF4D4F',
  other: '#4C8DFF',
}

/** 类别 → i18n key（UploadBox.cls 为后端 class_name，英文状态显示英文类别名） */
const CAT_I18N: Record<string, string> = {
  'recyclable waste': 'class.recyclable',
  'kitchen waste': 'class.kitchen',
  'hazardous waste': 'class.hazardous',
  'other waste': 'class.other',
}

export type ViewMode = 'anno' | 'raw' | 'split'

interface ResultCanvasProps {
  boxes: UploadBox[]
  mode: ViewMode
  /** 推理耗时 ms */
  durationMs: number
}

/** 标注图 / 原图 / 并排对比（Canvas 自绘检测框，还原 原型图/上传识别.html） */
export default function ResultCanvas({ boxes, mode, durationMs }: ResultCanvasProps) {
  const { t } = useTranslation()
  const wrapRef = useRef<HTMLDivElement>(null)
  const annoRef = useRef<HTMLCanvasElement>(null)
  const rawRef = useRef<HTMLCanvasElement>(null)
  const { token } = antdTheme.useToken()

  useEffect(() => {
    const wrap = wrapRef.current
    const anno = annoRef.current
    const raw = rawRef.current
    if (!wrap || !anno || !raw) return

    const width = wrap.clientWidth
    const height = Math.round((width * 9) / 16)
    const dpr = window.devicePixelRatio || 1

    const drawCanvas = (canvas: HTMLCanvasElement, drawBoxes: boolean) => {
      canvas.width = width * dpr
      canvas.height = height * dpr
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      ctx.scale(dpr, dpr)
      ctx.clearRect(0, 0, width, height)
      // 主题色渐变基底 + 淡网格
      const grad = ctx.createLinearGradient(0, 0, 0, height)
      grad.addColorStop(0, token.colorBgContainer)
      grad.addColorStop(1, token.colorFillSecondary)
      ctx.fillStyle = grad
      ctx.fillRect(0, 0, width, height)
      ctx.strokeStyle = token.colorBorder
      ctx.lineWidth = 1
      for (let c = 0; c < 16; c++) {
        ctx.beginPath()
        ctx.moveTo((width / 16) * c, 0)
        ctx.lineTo((width / 16) * c, height)
        ctx.stroke()
      }
      for (let r = 0; r < 9; r++) {
        ctx.beginPath()
        ctx.moveTo(0, (height / 9) * r)
        ctx.lineTo(width, (height / 9) * r)
        ctx.stroke()
      }
      if (drawBoxes) {
        for (const b of boxes) {
          const bx = b.x * width
          const by = b.y * height
          const bw = b.w * width
          const bh = b.h * height
          const color = CAT_COLORS[b.cat] ?? '#8A8A93'
          ctx.strokeStyle = color
          ctx.lineWidth = 2
          ctx.strokeRect(bx, by, bw, bh)
          // 标签（可回收框追加材质）
          let label = `${t(CAT_I18N[b.cls] ?? b.cls)} ${b.conf.toFixed(2)}`
          if (b.cat === 'recyclable' && b.material) {
            label += ` · ${t(`material.${b.material}`)}`
          }
          ctx.font = '10px ui-monospace, Consolas, monospace'
          const tw = ctx.measureText(label).width
          const lh = 14
          const ly = by - lh - 1 < 1 ? by + 1 : by - lh - 1
          ctx.fillStyle = `${color}33`
          ctx.beginPath()
          const r = 4
          ctx.roundRect(bx, ly, tw + 10, lh, r)
          ctx.fill()
          ctx.fillStyle = token.colorText
          ctx.fillText(label, bx + 5, ly + lh - 3)
        }
      }
    }

    drawCanvas(anno, mode !== 'raw')
    drawCanvas(raw, false)

    // split 模式：左右各半
    anno.style.width = mode === 'split' ? '50%' : '100%'
    raw.style.width = mode === 'split' ? '50%' : '100%'
    anno.style.left = '0'
    raw.style.left = mode === 'split' ? '50%' : '0'
  }, [boxes, mode, token])

  return (
    <div className="canvas-frame" ref={wrapRef} style={{ position: 'relative', background: token.colorBgContainer, borderRadius: 12, aspectRatio: '16/9', overflow: 'hidden' }}>
      <canvas ref={annoRef} style={{ position: 'absolute', top: 0 }} />
      <canvas ref={rawRef} style={{ position: 'absolute', top: 0 }} />
      {mode === 'split' && <div style={{ position: 'absolute', top: 0, bottom: 0, left: '50%', width: 1, background: token.colorBorder }} />}
      <div
        className="frame-sub"
        style={{
          position: 'absolute',
          right: 8,
          bottom: 8,
          background: `color-mix(in srgb, ${token.colorBgElevated} 80%, transparent)`,
          borderRadius: 6,
          padding: '2px 8px',
          fontSize: 11,
          color: token.colorTextTertiary,
        }}
      >
        {boxes.length} {t('upload.targetsUnit')} · {t('upload.inference')} {durationMs.toFixed(1)} ms
      </div>
    </div>
  )
}
