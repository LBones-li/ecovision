/**
 * 实时检测画框（PRD F-04）：16:9 canvas 覆盖 video，逐帧画检测框 + 四色标签。
 * Detection.box 绝对像素 [x1,y1,x2,y2]（模型 640 坐标系）→ 按 canvas 显示尺寸缩放（对齐 Upload 口径）。
 */

import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'

import type { components } from '@/api/types'

type Detection = components['schemas']['Detection']

/** 类别固定色（BR-07：可回收绿/厨余黄/有害红/其他蓝） */
const CAT_COLORS: Record<string, string> = {
  'recyclable waste': '#3DDC84',
  'kitchen waste': '#F5B841',
  'hazardous waste': '#FF4D4F',
  'other waste': '#4C8DFF',
}

/** 类别 → i18n key（英文状态显示英文类别名，与 Home 口径一致） */
const CAT_I18N: Record<string, string> = {
  'recyclable waste': 'class.recyclable',
  'kitchen waste': 'class.kitchen',
  'hazardous waste': 'class.hazardous',
  'other waste': 'class.other',
}

const MODEL_SIZE = 640

interface DetectionCanvasProps {
  detections: Detection[]
}

export default function DetectionCanvas({ detections }: DetectionCanvasProps) {
  const { t } = useTranslation()
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    const width = canvas.clientWidth || 640
    const height = canvas.clientHeight || 360
    canvas.width = width * dpr
    canvas.height = height * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    ctx.save()
    ctx.scale(dpr, dpr)

    for (const detection of detections) {
      const [x1, y1, x2, y2] = detection.box
      const color = CAT_COLORS[detection.class_name] ?? '#8A8A93'
      const bx = (x1 / MODEL_SIZE) * width
      const by = (y1 / MODEL_SIZE) * height
      const bw = ((x2 - x1) / MODEL_SIZE) * width
      const bh = ((y2 - y1) / MODEL_SIZE) * height
      ctx.strokeStyle = color
      ctx.lineWidth = 2
      ctx.strokeRect(bx, by, bw, bh)
      // 标签：类别 + 置信度（可回收框追加材质，i18n 用 material.*）
      let label = `${t(CAT_I18N[detection.class_name] ?? detection.class_name)} ${detection.confidence.toFixed(2)}`
      if (detection.class_name === 'recyclable waste' && detection.material) {
        label += ` · ${t(`material.${detection.material}`)}`
      }
      ctx.font = '11px sans-serif'
      const tw = ctx.measureText(label).width
      const labelY = Math.max(0, by - 18)
      ctx.fillStyle = `${color}cc`
      ctx.fillRect(bx, labelY, tw + 8, 18)
      ctx.fillStyle = '#fff'
      ctx.fillText(label, bx + 4, labelY + 13)
    }
    ctx.restore()
  }, [detections])

  return <canvas ref={ref} className="detect-canvas" style={{ width: '100%', height: '100%' }} />
}
