import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Segmented, Switch, Table } from 'antd'
import type { ColumnsType } from 'antd/es/table'

import { request } from '@/api/client'
import type { components } from '@/api/types'
import CatBarChart from '@/components/charts/CatBarChart'
import DonutChart from '@/components/charts/DonutChart'
import HeatmapChart from '@/components/charts/HeatmapChart'
import HourDistChart from '@/components/charts/HourDistChart'
import SplitBar from '@/components/charts/SplitBar'
import '@/styles/stats.css'

type StatsOverview = components['schemas']['StatsOverviewData']['data']

const CLASS_COLORS: Record<string, string> = {
  'recyclable waste': '#3DDC84',
  'kitchen waste': '#F5B841',
  'hazardous waste': '#FF4D4F',
  'other waste': '#4C8DFF',
}

/** 类别英文 → i18n key（zh/en 均有 class.* 扁平键，同 Home/Records） */
const CLASS_LABEL: Record<string, string> = {
  'recyclable waste': 'class.recyclable',
  'kitchen waste': 'class.kitchen',
  'hazardous waste': 'class.hazardous',
  'other waste': 'class.other',
}

const RANGE_MAP: Record<string, string> = { day: 'today', week: 'week', month: 'month' }

function toHourlyArray(hourly?: { hour?: string; count?: number }[]): number[] {
  const arr = new Array(24).fill(0)
  hourly?.forEach((h) => {
    const idx = parseInt(h.hour ?? '0', 10)
    if (!Number.isNaN(idx) && idx >= 0 && idx < 24) arr[idx] = h.count ?? 0
  })
  return arr
}

function fmtNum(n?: number): string {
  return n != null ? String(n) : '--'
}

export default function Stats() {
  const { t } = useTranslation()
  const [source, setSource] = useState<string>('all')
  const [range, setRange] = useState<string>('week')
  const [auto, setAuto] = useState(true)
  const [data, setData] = useState<StatsOverview | null>(null)
  const [focus, setFocus] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const params = new URLSearchParams({ source_type: source, range: RANGE_MAP[range] ?? 'week' })
      setData(await request<StatsOverview>(`/stats/overview?${params.toString()}`))
    } catch {
      setData(null)
    }
  }, [source, range])

  useEffect(() => {
    void load()
  }, [load])

  // 自动刷新 5s
  useEffect(() => {
    if (!auto) return
    const id = window.setInterval(() => void load(), 5000)
    return () => window.clearInterval(id)
  }, [auto, load])

  const kpi = data?.kpi
  const kpiCards: { label: string; value: string }[] =
    source === 'realtime'
      ? [
          { label: t('overview.kpi.sessions'), value: fmtNum(kpi?.realtime_sessions_today) },
          { label: t('overview.kpi.rtFps'), value: fmtNum(kpi?.realtime_fps) },
          { label: t('overview.kpi.inferTime'), value: kpi?.realtime_avg_ms != null ? kpi.realtime_avg_ms.toFixed(1) + 'ms' : '--' },
          { label: t('overview.kpi.avgConf'), value: kpi?.avg_confidence != null ? (kpi.avg_confidence * 100).toFixed(0) + '%' : '--' },
        ]
      : source === 'upload'
        ? [
            { label: t('overview.kpi.upBatches'), value: fmtNum(kpi?.upload_batches_today) },
            { label: t('overview.kpi.upFiles'), value: fmtNum(kpi?.upload_files_today) },
            { label: t('overview.kpi.upPerBatch'), value: fmtNum(kpi?.avg_targets_per_batch) },
            { label: t('overview.kpi.avgConf'), value: kpi?.avg_confidence != null ? (kpi.avg_confidence * 100).toFixed(0) + '%' : '--' },
          ]
        : [
            { label: t('overview.kpi.cumTotal'), value: fmtNum(kpi?.total_records) },
            { label: t('overview.kpi.todayTotal'), value: fmtNum(kpi?.today_records) },
            { label: t('overview.kpi.avgConf'), value: kpi?.avg_confidence != null ? (kpi.avg_confidence * 100).toFixed(0) + '%' : '--' },
            { label: t('overview.kpi.datasetTotal'), value: '11.7k' },
          ]

  const hourlyArr = toHourlyArray(data?.hourly)
  const rt = data?.source_compare?.realtime ?? 0
  const up = data?.source_compare?.upload ?? 0

  const catColumns: ColumnsType<{ class_name: string; count: number }> = [
    { title: t('overview.th.cat'), dataIndex: 'class_name', render: (v) => <span><i className="cat-dot" style={{ background: CLASS_COLORS[v] ?? '#8a8a93' }} />{v ? t(CLASS_LABEL[v] ?? 'common.unknown') : '--'}</span> },
    { title: t('overview.th.count'), dataIndex: 'count', width: 90 },
    { title: t('overview.th.share'), dataIndex: 'count', width: 90, render: (v) => `${(((v ?? 0) / Math.max(data?.kpi?.total_records ?? 1, 1)) * 100).toFixed(1)}%` },
  ]

  const datasetSegments = (data?.category_distribution ?? []).map((c) => ({
    label: t(CLASS_LABEL[c.class_name] ?? 'common.unknown'),
    value: c.count ?? 0,
    color: CLASS_COLORS[c.class_name] ?? '#8a8a93',
  }))

  return (
    <div className="page-stats">
      <div className="toolbar">
        <Segmented
          value={source}
          onChange={(v) => { setSource(v as string); setFocus(null) }}
          options={[
            { label: t('overview.filter.all'), value: 'all' },
            { label: t('common.src.realtime'), value: 'realtime' },
            { label: t('common.src.upload'), value: 'upload' },
          ]}
        />
        <Segmented
          value={range}
          onChange={setRange}
          options={[
            { label: t('overview.range.day'), value: 'day' },
            { label: t('overview.range.week'), value: 'week' },
            { label: t('overview.range.month'), value: 'month' },
          ]}
        />
        <span className="flex-sp" />
        <label className="auto-lab">{t('overview.auto')} <Switch size="small" checked={auto} onChange={setAuto} /></label>
      </div>

      {/* KPI 三组 */}
      <div className="kpi-grid">
        {kpiCards.map((c) => (
          <div className="card kpi-card" key={c.label}>
            <div className="kpi-label">{c.label}</div>
            <div className="kpi-num">{c.value}</div>
          </div>
        ))}
      </div>

      <div className="stats-grid">
        {/* 主列 */}
        <main className="col-main">
          <div className="duo">
            <div className="card">
              <div className="card-hd"><span className="card-title">{t('overview.catTitle')}</span></div>
              <CatBarChart
                data={(data?.category_distribution ?? []).map((c) => ({ class_name: c.class_name ?? '', count: c.count ?? 0 }))}
                colors={CLASS_COLORS}
                focusKey={focus}
                onFocus={(k) => setFocus(focus === k ? null : k)}
              />
            </div>
            <div className="card">
              <div className="card-hd"><span className="card-title">{t('overview.srcTitle')}</span></div>
              <div className="src-top">
                <div className="src-num"><span>{t('common.src.realtime')}</span><b>{rt}</b></div>
                <div className="src-num"><span>{t('common.src.upload')}</span><b>{up}</b></div>
              </div>
              <SplitBar left={rt} right={up} height={10} />
              <div className="cbox">
                <HourDistChart mode="realtime" realtime={hourlyArr} upload={[]} currentHour={new Date().getHours()} />
              </div>
            </div>
          </div>

          <div className="duo">
            <div className="card">
              <div className="card-hd"><span className="card-title">{t('overview.hourTitle')}</span></div>
              <div className="cbox">
                <HourDistChart mode="stacked" realtime={hourlyArr} upload={[]} currentHour={new Date().getHours()} />
              </div>
            </div>
            <div className="card">
              <div className="card-hd"><span className="card-title">{t('overview.heatTitle')}</span></div>
              <HeatmapChart rows={[{ label: t('overview.kpi.todayTotal'), values: hourlyArr }]} colLabels={['0', '6', '12', '18', '24']} />
            </div>
          </div>

          <div className="card">
            <div className="card-hd"><span className="card-title">{t('overview.tableTitle')}</span></div>
            <Table rowKey="class_name" columns={catColumns} dataSource={(data?.category_distribution ?? []).map((c) => ({ class_name: c.class_name ?? '', count: c.count ?? 0 }))} size="small" pagination={false} />
          </div>
        </main>

        {/* 右栏 */}
        <aside className="col-side">
          <div className="card">
            <div className="card-hd"><span className="card-title">{t('overview.datasetTitle')}</span></div>
            <DonutChart segments={datasetSegments} centerValue={datasetSegments.reduce((a, s) => a + s.value, 0)} centerLabel={t('overview.dataset.total')} size={140} />
          </div>
          <div className="card">
            <div className="card-hd"><span className="card-title">{t('overview.quality')}</span></div>
            <div className="q-row"><span>{t('overview.quality.annot')}</span><div className="bar-h"><i style={{ width: '96%', background: '#3DDC84' }} /></div><b>96%</b></div>
            <div className="q-row"><span>{t('overview.quality.balance')}</span><div className="bar-h"><i style={{ width: '82%', background: '#F5B841' }} /></div><b>82%</b></div>
            <div className="q-row"><span>{t('overview.quality.dup')}</span><div className="bar-h"><i style={{ width: '3%', background: '#3DDC84' }} /></div><b>3%</b></div>
          </div>
        </aside>
      </div>
    </div>
  )
}
