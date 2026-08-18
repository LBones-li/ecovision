import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import * as echarts from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { useEffect, useRef } from 'react'
import { theme as antdTheme } from 'antd'

echarts.use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

export interface TrendPoint {
  date: string
  count: number
}

export interface TrendSeries {
  name: string
  color: string
  data: number[]
}

interface TrendLineProps {
  /** 单系列折线（x 轴日期由 data 提供） */
  data: TrendPoint[]
  /** 多系列折线（数据概览来源对比；data 提供 x 轴日期） */
  series?: TrendSeries[]
  height?: number
}

/** 简单折线趋势图（ECharts 封装；多系列支持来源对比，向后兼容单系列） */
export default function TrendLine({ data, series, height = 220 }: TrendLineProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<ReturnType<typeof echarts.init> | null>(null)
  const { token } = antdTheme.useToken()

  // 图表实例仅挂载时 init 一次、卸载时 dispose（避免每次 data 变化重建导致实例叠加）
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    chartRef.current = echarts.init(container)
    return () => {
      chartRef.current?.dispose()
      chartRef.current = null
    }
  }, [])

  // 数据/主题变化：setOption 更新（单实例）；空数据时仅渲染坐标轴/网格（刻度尺）
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return

    const multiSeries = series?.map((s) => ({
      type: 'line',
      smooth: true,
      showSymbol: false,
      name: s.name,
      data: s.data,
      itemStyle: { color: s.color },
      lineStyle: { color: s.color, width: 2 },
    }))
    const lineSeries = multiSeries ?? [
      {
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: data.map((item) => item.count),
        itemStyle: { color: '#E8542F' },
        lineStyle: { color: '#E8542F', width: 2 },
        areaStyle: { color: 'rgba(232, 84, 47, 0.12)' },
      },
    ]

    chart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 40, right: 16, top: 24, bottom: 28 },
      tooltip: { trigger: 'axis' },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: data.map((item) => item.date),
        axisLine: { lineStyle: { color: token.colorBorder } },
        axisLabel: { color: token.colorTextTertiary, fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { color: token.colorBorder } },
        axisLabel: { color: token.colorTextTertiary, fontSize: 11 },
      },
      series: lineSeries,
      legend: multiSeries ? { textStyle: { color: token.colorTextTertiary }, top: 0, right: 0 } : undefined,
    })

    const handleResize = () => chart.resize()
    window.addEventListener('resize', handleResize)
    return () => window.removeEventListener('resize', handleResize)
  }, [data, series, token])

  return <div ref={containerRef} style={{ height, width: '100%' }} />
}
