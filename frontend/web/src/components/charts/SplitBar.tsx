/**
 * 双色堆叠条（数据概览来源对比 / 识别历史来源构成 / 明细表来源占比）。
 * 纯 CSS，跨页复用。
 */

interface SplitBarProps {
  left: number
  right: number
  leftColor?: string
  rightColor?: string
  height?: number
  /** 比例模式（两值相除）；false 时按总和占比 */
  percentage?: boolean
}

export default function SplitBar({
  left,
  right,
  leftColor = '#E8542F',
  rightColor = '#4C8DFF',
  height = 8,
  percentage = true,
}: SplitBarProps) {
  const total = left + right || 1
  const leftPct = Math.max(0, Math.min(100, (left / total) * 100))
  return (
    <div
      className="splitbar"
      style={{
        display: 'flex',
        height,
        borderRadius: height / 2,
        overflow: 'hidden',
        background: 'var(--colorFillSecondary, #1e1e23)',
      }}
    >
      <div style={{ width: `${percentage ? leftPct : (left / total) * 100}%`, background: leftColor, transition: 'width .4s ease' }} />
      <div style={{ flex: 1, background: rightColor, transition: 'width .4s ease' }} />
    </div>
  )
}
