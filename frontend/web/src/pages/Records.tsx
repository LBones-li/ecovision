import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button, DatePicker, Drawer, Input, Segmented, Table, Tag, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import dayjs from 'dayjs'

import { request } from '@/api/client'
import type { components } from '@/api/types'
import '@/styles/records.css'

type RecordItem = components['schemas']['RecordItem']
type RecordsPageData = components['schemas']['RecordsPage']['data']
type RecordsSummaryData = components['schemas']['RecordsSummaryData']['data']
type RecordDetailData = components['schemas']['RecordDetailData']['data']

const CLASS_COLORS: Record<string, string> = {
  'recyclable waste': '#3DDC84',
  'kitchen waste': '#F5B841',
  'hazardous waste': '#FF4D4F',
  'other waste': '#4C8DFF',
}

/** 类别英文 → i18n key（zh/en 均有 class.* 扁平键，同 Home.tsx） */
const CLASS_LABEL: Record<string, string> = {
  'recyclable waste': 'class.recyclable',
  'kitchen waste': 'class.kitchen',
  'hazardous waste': 'class.hazardous',
  'other waste': 'class.other',
}

const SOURCE_COLORS: Record<string, string> = { realtime: '#E8542F', upload: '#4C8DFF' }

const STATUS_META: Record<string, { color: string; textKey: string }> = {
  normal: { color: 'green', textKey: 'common.status.normal' },
  low_confidence: { color: 'orange', textKey: 'common.status.lowconf' },
  alert: { color: 'red', textKey: 'common.status.alert' },
}

/** 日期筛选 → 起止时间（UTC ISO） */
function rangeBounds(range: string): { start?: string; end?: string } {
  const now = dayjs()
  if (range === 'today') return { start: now.startOf('day').toISOString() }
  if (range === '30d') return { start: now.subtract(29, 'day').startOf('day').toISOString() }
  return { start: now.subtract(6, 'day').startOf('day').toISOString() } // 7d 默认
}

function fmtTime(iso?: string): string {
  if (!iso) return '--'
  return dayjs(iso).format('MM-DD HH:mm')
}

export default function Records() {
  const { t } = useTranslation()
  const [sourceType, setSourceType] = useState<string>('all')
  const [range, setRange] = useState<string>('7d')
  const [custom, setCustom] = useState<[string, string] | null>(null)
  const [keyword, setKeyword] = useState('')
  const [sortBy, setSortBy] = useState<'time' | 'confidence'>('time')
  const [order, setOrder] = useState<'desc' | 'asc'>('desc')
  const [page, setPage] = useState(1)
  const [size] = useState(20)
  const [total, setTotal] = useState(0)
  const [items, setItems] = useState<RecordItem[]>([])
  const [loading, setLoading] = useState(false)
  const [summary, setSummary] = useState<RecordsSummaryData | null>(null)
  const [detail, setDetail] = useState<RecordDetailData | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(false)

  const loadRecords = useCallback(async () => {
    setLoading(true)
    try {
      const bounds = custom ? { start: custom[0], end: custom[1] } : rangeBounds(range)
      const params: Record<string, string> = { page: String(page), size: String(size), sort_by: sortBy, order }
      if (sourceType !== 'all') params.source_type = sourceType
      if (keyword) params.keyword = keyword
      if (bounds.start) params.start_time = bounds.start
      if (bounds.end) params.end_time = bounds.end
      const data = await request<RecordsPageData>(`/records?${new URLSearchParams(params).toString()}`)
      setItems(data.items)
      setTotal(data.total)
    } catch {
      setItems([])
      setTotal(0)
    } finally {
      setLoading(false)
    }
  }, [page, size, sourceType, range, custom, keyword, sortBy, order])

  const loadSummary = useCallback(async () => {
    try {
      const params: Record<string, string> = {}
      if (sourceType !== 'all') params.source_type = sourceType
      if (keyword) params.keyword = keyword
      setSummary(await request<RecordsSummaryData>(`/records/summary?${new URLSearchParams(params).toString()}`))
    } catch {
      setSummary(null)
    }
  }, [sourceType, keyword])

  useEffect(() => {
    void loadRecords()
  }, [loadRecords])
  useEffect(() => {
    void loadSummary()
  }, [loadSummary])

  const openDetail = async (id: number) => {
    try {
      setDetail(await request<RecordDetailData>(`/records/${id}`))
      setDrawerOpen(true)
    } catch {
      message.error(t('history.notFound'))
    }
  }

  const exportCsv = async () => {
    const bounds = custom ? { start: custom[0], end: custom[1] } : rangeBounds(range)
    const params: Record<string, string> = { size: '1000' }
    if (sourceType !== 'all') params.source_type = sourceType
    if (keyword) params.keyword = keyword
    if (bounds.start) params.start_time = bounds.start
    try {
      const data = await request<RecordItem[]>(`/records?${new URLSearchParams(params).toString()}`)
      const head = t('history.csvHead') + '\n'
      const rows = data.map((r) => {
        const esc = (v: string) => (/^[=+\-@]/.test(v) ? `'${v}` : v)
        return [r.created_at, r.source_type, r.top_class ?? '', String(r.confidence ?? ''), String(r.session_code ?? ''), String(r.source_name ?? ''), r.status ?? '']
          .map((v) => esc(v))
          .join(',')
      })
      const blob = new Blob([`\uFEFF${head}${rows.join('\n')}`], { type: 'text/csv;charset=utf-8' })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = t('history.csvName', { date: dayjs().format('YYYYMMDD') })
      a.click()
      URL.revokeObjectURL(a.href)
    } catch {
      message.error(t('history.exportFail'))
    }
  }

  const columns: ColumnsType<RecordItem> = [
    { title: t('history.th.time'), dataIndex: 'created_at', width: 130, render: (v) => <span className="mono">{fmtTime(v)}</span>, sorter: true, sortOrder: sortBy === 'time' ? (order === 'desc' ? 'descend' : 'ascend') : undefined },
    { title: t('history.th.src'), dataIndex: 'source_type', width: 90, render: (v) => <Tag color={SOURCE_COLORS[v]}>{v === 'realtime' ? t('common.src.realtime') : t('common.src.upload')}</Tag> },
    { title: t('history.th.cat'), dataIndex: 'top_class', render: (v) => <span><i className="cat-dot" style={{ background: CLASS_COLORS[v] ?? '#8a8a93' }} />{v ? t(CLASS_LABEL[v] ?? 'common.unknown') : '--'}</span> },
    { title: t('history.th.conf'), dataIndex: 'confidence', width: 90, render: (v) => <span className="mono">{v != null ? (v * 100).toFixed(0) + '%' : '--'}</span>, sorter: true, sortOrder: sortBy === 'confidence' ? (order === 'desc' ? 'descend' : 'ascend') : undefined },
    { title: t('history.th.sid'), dataIndex: 'session_code', width: 160, render: (v) => <span className="mono">{v ?? '--'}</span> },
    { title: t('history.th.status'), dataIndex: 'status', width: 90, render: (v) => <Tag color={STATUS_META[v]?.color}>{STATUS_META[v]?.textKey ? t(STATUS_META[v].textKey) : v}</Tag> },
  ]

  const summaryTotal = summary?.total ?? 0
  const sumRt = summary?.source_distribution?.realtime ?? 0
  const topMax = Math.max(...(summary?.top_classes?.map((c) => c.count) ?? [1]))

  return (
    <div className="page-records">
      {/* 工具栏 */}
      <div className="toolbar">
        <Segmented
          value={sourceType}
          onChange={(v) => setSourceType(v as string)}
          options={[
            { label: t('history.filter.all'), value: 'all' },
            { label: t('common.src.realtime'), value: 'realtime' },
            { label: t('common.src.upload'), value: 'upload' },
          ]}
        />
        <Segmented
          value={range}
          onChange={(v) => { setRange(v as string); setCustom(null) }}
          options={[
            { label: t('history.range.today'), value: 'today' },
            { label: t('history.range.7d'), value: '7d' },
            { label: t('history.range.30d'), value: '30d' },
            { label: t('history.range.custom'), value: 'custom' },
          ]}
        />
        {range === 'custom' && (
          <DatePicker.RangePicker
            onChange={(_, ds) => {
              if (ds[0] && ds[1]) setCustom([dayjs(ds[0]).startOf('day').toISOString(), dayjs(ds[1]).endOf('day').toISOString()])
            }}
          />
        )}
        <Input.Search allowClear placeholder={t('history.searchPh')} style={{ width: 220 }} onChange={(e) => setKeyword(e.target.value)} />
        <span className="flex-sp" />
        <Button onClick={exportCsv}>{t('history.export')}</Button>
      </div>

      <div className="records-grid">
        {/* 主列 */}
        <main className="col-main">
          <div className="card">
            <div className="card-hd">
              <span className="card-title">{t('history.tblTitle')}</span>
              <span className="card-sub">{t('history.tblSub', { total, shown: items.length })}</span>
            </div>
            <Table
              rowKey="id"
              columns={columns}
              dataSource={items}
              loading={loading}
              size="small"
              pagination={{ current: page, pageSize: size, total, onChange: setPage, showSizeChanger: false }}
              onChange={(_, __, sorter) => {
                const s = Array.isArray(sorter) ? sorter[0] : sorter
                if (s?.order) {
                  setSortBy(s.columnKey === 'confidence' ? 'confidence' : 'time')
                  setOrder(s.order === 'ascend' ? 'asc' : 'desc')
                }
              }}
              onRow={(r) => ({ onClick: () => void openDetail(r.id), style: { cursor: 'pointer' } })}
            />
          </div>
        </main>

        {/* 右栏 */}
        <aside className="col-side">
          <div className="card">
            <div className="card-hd"><span className="card-title">{t('history.summaryTitle')}</span></div>
            <div className="sum-total">{t('history.sumPrefix')}{summaryTotal}{t('history.sumSuffix')}</div>
            <div className="splitbar" style={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden', margin: '10px 0' }}>
              <div style={{ width: `${(sumRt / Math.max(summaryTotal, 1)) * 100}%`, background: '#E8542F' }} />
              <div style={{ flex: 1, background: '#4C8DFF' }} />
            </div>
            <div className="sum-kpis">
              <div><span>{t('history.sumAvgConf')}</span><b>{(summary?.avg_confidence ?? 0) > 0 ? ((summary?.avg_confidence ?? 0) * 100).toFixed(0) + '%' : '--'}</b></div>
              <div><span>{t('history.sumAlerts')}</span><b>{summary?.alert_count ?? 0}</b></div>
            </div>
          </div>
          <div className="card">
            <div className="card-hd"><span className="card-title">{t('history.catTopTitle')}</span></div>
            {summary?.top_classes?.map((c) => (
              <div className="cat-row" key={c.class_name}>
                <i className="cat-dot" style={{ background: CLASS_COLORS[c.class_name] ?? '#8a8a93' }} />
                <span>{t(CLASS_LABEL[c.class_name] ?? 'common.unknown')}</span>
                <div className="bar-h"><i style={{ width: `${(c.count / topMax) * 100}%` }} /></div>
                <b>{c.count}</b>
              </div>
            ))}
          </div>
        </aside>
      </div>

      {/* 详情抽屉 */}
      <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)} width={420} title={detail ? `${detail.record.top_class ? t(CLASS_LABEL[detail.record.top_class] ?? 'common.unknown') : t('history.record')} · ${fmtTime(detail.record.created_at)}` : ''}>
        {detail && (
          <>
            <div className="drawer-info">
              <div><span>{t('history.drawer.src')}</span><b>{detail.record.source_type === 'realtime' ? t('common.src.realtime') : t('common.src.upload')}</b></div>
              <div><span>{t('history.drawer.sid')}</span><b className="mono">{detail.record.session_code ?? '--'}</b></div>
              <div><span>{t('history.drawer.time')}</span><b>{fmtTime(detail.record.created_at)}</b></div>
              <div><span>{t('history.drawer.dur')}</span><b>{detail.record.inference_time_ms?.toFixed(1)}ms</b></div>
              <div><span>{t('history.drawer.model')}</span><b>{detail.record.model_version}</b></div>
            </div>
            <div className="det-list">
              {detail.detections?.length ? detail.detections.map((d, i) => (
                <div className="det-item" key={i}>
                  <i className="cat-dot" style={{ background: CLASS_COLORS[d.class_name] ?? '#8a8a93' }} />
                  <span>{t(CLASS_LABEL[d.class_name] ?? 'common.unknown')}</span>
                  {d.material && <em className="det-mat">{t(`material.${d.material}`)}</em>}
                  <b className="mono">{d.confidence.toFixed(2)}</b>
                </div>
              )) : <div className="empty-detail">{t('common.none')}</div>}
            </div>
          </>
        )}
      </Drawer>
    </div>
  )
}
