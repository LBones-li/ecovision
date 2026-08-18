import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { ApiError, uploadFile } from '@/api/client'
import DropZone from '@/components/upload/DropZone'
import { type UploadBox, type ViewMode } from '@/components/upload/ResultCanvas'
import { useAuth } from '@/stores/useAuth'
import '@/styles/upload.css'

type QueueStatus = 'queued' | 'recognizing' | 'done' | 'failed'

interface QueueItem {
  id: number
  name: string
  size: number
  status: QueueStatus
  progress: number
  elapsed: number
  boxes: UploadBox[]
  durationMs: number
  conf: number
  image?: string
  imageUrl?: string
  error?: string
}

/** /detect/upload 响应 data（对齐 contracts DetectResponse） */
interface DetectResult {
  detections: { class_id: number; class_name: string; confidence: number; box: number[]; area?: number; material?: string | null }[]
  counts?: Record<string, number>
  inference_time_ms?: number
  annotated_image_base64?: string | null
  record_id?: number | null
  session_id?: number | null
  status?: string
  confidence?: number | null
}

const CLASS_CAT: Record<string, string> = {
  'recyclable waste': 'recyclable',
  'kitchen waste': 'kitchen',
  'hazardous waste': 'harmful',
  'other waste': 'other',
}

const MODEL_SIZE = 640

/** 后端 Detection.box 绝对像素 [x1,y1,x2,y2] → ResultCanvas 归一化 [x,y,w,h] */
function toUploadBox(d: DetectResult['detections'][number]): UploadBox {
  const cat = CLASS_CAT[d.class_name] ?? d.class_name
  const [x1, y1, x2, y2] = d.box
  return {
    cls: d.class_name,
    cat,
    conf: d.confidence,
    x: x1 / MODEL_SIZE,
    y: y1 / MODEL_SIZE,
    w: (x2 - x1) / MODEL_SIZE,
    h: (y2 - y1) / MODEL_SIZE,
    material: d.material ?? undefined,
  }
}

interface HistoryItem {
  id: number
  time: string
  name: string
  targets: number
  top: string
  boxes: UploadBox[]
  durationMs: number
  conf: number
}

const CLASS_LABEL: Record<string, string> = {
  recyclable: 'class.recyclable',
  kitchen: 'class.kitchen',
  harmful: 'class.hazardous',
  other: 'class.other',
}

/** CSV 导出固定英文类别（头已英文，保持导出文件语言一致） */
const CAT_EN: Record<string, string> = {
  recyclable: 'Recyclable',
  kitchen: 'Kitchen',
  harmful: 'Hazardous',
  other: 'Other',
}

const RECOG_MS = 1200

/** 上传识别页（还原 原型图/上传识别.html + PRD F-04/05/06 三输入项 + 缺失交互） */
export default function Upload() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const isGuest = useAuth((s) => s.isGuest)

  const [queue, setQueue] = useState<QueueItem[]>([])
  const [busy, setBusy] = useState(false)
  const [mode, setMode] = useState<ViewMode>('anno')
  const [currentIdx, setCurrentIdx] = useState<number | null>(null)
  const [viewingHistory, setViewingHistory] = useState(false)

  // PRD F-04/05/06 三输入项
  const [confThreshold, setConfThreshold] = useState(0.6)
  const [saveOriginal, setSaveOriginal] = useState(true)
  const [remark, setRemark] = useState('')

  // 历史
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [kw, setKw] = useState('')

  // 会话统计
  const [startTs, setStartTs] = useState<number | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const timerRef = useRef<number | null>(null)

  const doneItems = queue.filter((q) => q.status === 'done')
  const doneBoxes = doneItems.flatMap((q) => q.boxes) // 本批全部完成项的检测框聚合（明细/类别分布用）
  const failedCount = queue.filter((q) => q.status === 'failed').length

  // 已耗时计时
  useEffect(() => {
    if (!busy || !startTs) return
    const id = window.setInterval(() => setElapsed((Date.now() - startTs) / 1000), 500)
    timerRef.current = id
    return () => { if (timerRef.current) window.clearInterval(timerRef.current) }
  }, [busy, startTs])

  const current = currentIdx !== null ? queue[currentIdx] : null

  const handleFiles = (files: File[]) => {
    if (isGuest) {
      navigate('/login')
      return
    }
    filesRef.current = files
    const items: QueueItem[] = files.map((f, i) => ({
      id: Date.now() + i,
      name: f.name,
      size: f.size,
      status: 'queued',
      progress: 0,
      elapsed: 0,
      boxes: [],
      durationMs: 0,
      conf: 0,
      imageUrl: URL.createObjectURL(f), // 原图（标注图/原图/并排三视图用）
    }))
    setQueue(items)
    setCurrentIdx(null)
    setViewingHistory(false)
    setBusy(false)
  }

  const startTsRef = useRef<number | null>(null)
  const timerRef2 = useRef<number | null>(null)
  const queueRef = useRef<QueueItem[]>([])
  const filesRef = useRef<File[]>([])

  /** 逐文件真实识别（C-01 /detect/upload），串行避免 _PREDICT_LOCK 排队紊乱 */
  const startBatch = async () => {
    if (busy || queue.length === 0) return
    queueRef.current = queue
    setBusy(true)
    startTsRef.current = Date.now()
    setStartTs(startTsRef.current)
    setElapsed(0)
    const items = queueRef.current
    const done: QueueItem[] = []
    for (let i = 0; i < items.length; i++) {
      const file = filesRef.current[i]
      setQueue((prev) => prev.map((q, qi) => (qi === i ? { ...q, status: 'recognizing', progress: 30 } : q)))
      try {
        if (!file) throw new Error(t('upload.errNoFile'))
        const formData = new FormData()
        formData.append('file', file)
        formData.append('conf_threshold', String(confThreshold))
        formData.append('remark', remark)
        formData.append('save_original', String(saveOriginal))
        const data = await uploadFile<DetectResult>('/detect/upload', formData)
        const boxes = (data.detections ?? []).map(toUploadBox)
        const doneItem: QueueItem = {
          ...items[i],
          status: 'done',
          progress: 100,
          boxes,
          durationMs: data.inference_time_ms ?? 0,
          conf: data.confidence ?? (boxes.reduce((a, b) => a + b.conf, 0) / (boxes.length || 1)),
          image: data.annotated_image_base64 ?? undefined,
        }
        done.push(doneItem)
        setQueue((prev) => prev.map((q, qi) => (qi === i ? doneItem : q)))
        if (i === 0) setCurrentIdx(0)
      } catch (e) {
        const msg = e instanceof ApiError ? e.message : t('upload.errRecognize')
        setQueue((prev) => prev.map((q, qi) => (qi === i ? { ...q, status: 'failed', progress: 0, error: msg } : q)))
      }
    }
    setBusy(false)
    setElapsed((Date.now() - (startTsRef.current ?? Date.now())) / 1000)
    if (done.length) {
      setHistory((h) => [
        ...done.map((q) => ({
          id: q.id,
          time: new Date().toISOString().slice(0, 19).replace('T', ' '),
          name: q.name,
          targets: q.boxes.length,
          top: q.boxes[0]?.cat ?? 'other',
          boxes: q.boxes,
          durationMs: q.durationMs,
          conf: q.conf,
        })),
        ...h,
      ])
    }
  }

  useEffect(() => {
    return () => { if (timerRef2.current) window.clearInterval(timerRef2.current) }
  }, [])

  const retryItem = (id: number) => {
    setQueue((prev) => prev.map((q) => (q.id === id ? { ...q, status: 'queued', progress: 0 } : q)))
  }

  const clearQueue = () => {
    if (busy) return
    if (!window.confirm(t('common.confirm'))) return
    setQueue([])
    setCurrentIdx(null)
    setBusy(false)
    setElapsed(0)
    setStartTs(null)
  }

  const viewHistory = (h: HistoryItem) => {
    setViewingHistory(true)
    setQueue((prev) => {
      const item: QueueItem = {
        id: h.id,
        name: h.name,
        size: 0,
        status: 'done',
        progress: 100,
        elapsed: 0,
        boxes: h.boxes,
        durationMs: h.durationMs,
        conf: h.conf,
      }
      return [item, ...prev.filter((p) => p.id !== h.id)]
    })
    setCurrentIdx(0)
  }

  const backToBatch = () => {
    setViewingHistory(false)
    setQueue((prev) => prev.filter((q) => q.id !== history.find((h) => h.id === q.id)?.id))
    setCurrentIdx(0)
  }

  const exportCsv = () => {
    const head = 'Time,File,Targets,Top Class\n'
    const rows = history
      .filter((h) => h.name.toLowerCase().includes(kw.toLowerCase()))
      .map((h) => `${h.time},${h.name},${h.targets},${CAT_EN[h.top] ?? h.top}\n`)
      .join('')
    const blob = new Blob([`\uFEFF${head}${rows}`], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = 'recognition_history.csv'
    a.click()
    URL.revokeObjectURL(a.href)
  }

  const filteredHistory = history.filter((h) => h.name.toLowerCase().includes(kw.toLowerCase()))
  const sessionTargets = doneItems.reduce((a, q) => a + q.boxes.length, 0)
  const avgConf = doneItems.length
    ? doneItems.reduce((a, q) => a + q.conf, 0) / doneItems.length
    : 0
  const remaining = queue.length - doneItems.length - failedCount

  return (
    <div className="upload-layout">
      <main className="main-col">
        {/* A 上传卡 */}
        <section className="card">
          <DropZone onFiles={handleFiles} busy={busy} />
          {/* PRD F-04/05/06 三输入项 */}
          <div className="upload-opts">
            <div className="opt-item">
              <span className="opt-label">{t('upload.confThreshold')}</span>
              <input type="range" min={0.1} max={0.9} step={0.05} value={confThreshold} onChange={(e) => setConfThreshold(Number(e.target.value))} />
              <b className="opt-val">{confThreshold.toFixed(2)}</b>
            </div>
            <label className="opt-item opt-switch">
              <span className="opt-label">{t('upload.saveOriginal')}</span>
              <input type="checkbox" checked={saveOriginal} onChange={(e) => setSaveOriginal(e.target.checked)} />
              <span className="opt-hint">{t('upload.saveOriginalHint')}</span>
            </label>
            <div className="opt-item opt-text">
              <span className="opt-label">{t('upload.remark')}</span>
              <input type="text" placeholder={t('upload.remarkPlaceholder')} value={remark} onChange={(e) => setRemark(e.target.value)} />
            </div>
          </div>
          {queue.length > 0 && (
            <div className="queue">
              <div className="queue-hd">
                <span className="card-title">{t('upload.queue')}</span>
                <div className="btn-row">
                  <button className="btn btn-ghost" onClick={clearQueue} disabled={busy}>{t('upload.clear')}</button>
                  <button className="btn btn-primary" onClick={startBatch} disabled={busy || queue.length === 0}>{t('upload.startBatch')}</button>
                </div>
              </div>
              <div className="queue-list">
                {queue.map((q) => (
                  <div className="queue-item" key={q.id} data-id={q.id}>
                    <div className="thumb">{q.name.slice(0, 1).toUpperCase()}</div>
                    <div className="qi-info">
                      <div className="qi-name">{q.name}</div>
                      <div className="qi-meta">
                        {(q.size / 1024).toFixed(0)}KB ·{' '}
                        {q.status === 'done' ? t('upload.statusDone')
                          : q.status === 'failed' ? t('upload.statusFailed')
                          : q.status === 'recognizing' ? t('upload.statusRunning') : t('upload.statusQueued')}
                        {q.elapsed > 0 ? ` · ${q.elapsed.toFixed(1)}s` : ''}
                      </div>
                    </div>
                    <div className={`qi-bar progress-bar ${q.status}`}>
                      <div className="bar" style={{ width: `${q.progress}%` }} />
                    </div>
                    {q.status === 'failed' && <button className="btn-text" onClick={() => retryItem(q.id)}>{t('upload.retry')}</button>}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* B 对比卡 */}
        <section className="card">
          <div className="card-hd">
            <span className="card-title">{t('upload_title')}</span>
            <div className="tabs">
              {(['anno', 'raw', 'split'] as ViewMode[]).map((m) => (
                <button key={m} className={`tab ${mode === m ? 'active' : ''}`} data-tab={m} onClick={() => setMode(m)}>
                  {m === 'anno' ? t('upload.compareAnno') : m === 'raw' ? t('upload.compareRaw') : t('upload.compareSplit')}
                </button>
              ))}
            </div>
          </div>
          {current && current.status === 'done' ? (
            /* 三视图：标注图=后端光栅图 / 原图=上传文件 / 并排=原图+标注图 */
            mode === 'split' ? (
              <div className="img-split">
                <img src={current.imageUrl} alt="原图" className="anno-img" />
                <img src={current.image} alt="标注图" className="anno-img" />
              </div>
            ) : (
              <img src={mode === 'raw' ? current.imageUrl : current.image} className="anno-img" alt="识别结果" />
            )
          ) : (
            <div className="canvas-empty">{t('upload.emptyDetail')}</div>
          )}
        </section>

        {/* C 结果三卡 */}
        <div className="c-grid">
          <section className="card">
            <div className="card-hd"><span className="card-title">{t('upload.categoryDist')}</span></div>
            <div className="donut-static">
              {['recyclable', 'kitchen', 'harmful', 'other'].map((cat) => {
                const cnt = doneBoxes.filter((b) => b.cat === cat).length
                const total = doneBoxes.length || 1
                const pct = (cnt / total) * 100
                return (
                  <div className="cat-row" key={cat}>
                    <i className="dot" style={{ background: { recyclable: '#3DDC84', kitchen: '#F5B841', harmful: '#FF4D4F', other: '#4C8DFF' }[cat] }} />
                    <span>{t(CLASS_LABEL[cat])}</span>
                    <b>{cnt}</b>
                    <span className="pct">{pct.toFixed(0)}%</span>
                  </div>
                )
              })}
            </div>
          </section>

          <section className="card">
            <div className="card-hd"><span className="card-title">{t('upload.detailTable')}</span></div>
            <div className="tbl-wrap">
              <table className="detail-tbl">
                <thead><tr><th>{t('upload.colIndex')}</th><th>{t('upload.colClass')}</th><th>{t('upload.colConf')}</th><th>{t('upload.colBox')}</th><th>{t('upload.colLevel')}</th></tr></thead>
                <tbody>
                  {doneBoxes.length > 0
                    ? [...doneBoxes].sort((a, b) => b.conf - a.conf).map((b, i) => {
                        const lv = b.conf >= 0.8 ? [t('upload.levelHigh'), 'badge-green'] : b.conf >= 0.6 ? [t('upload.levelMid'), 'badge-blue'] : [t('upload.levelLow'), 'badge-yellow']
                        return (
                          <tr key={i}>
                            <td>{i + 1}</td>
                            <td>{t(CLASS_LABEL[b.cat] ?? b.cls)}</td>
                            <td className="mono">{b.conf.toFixed(2)}</td>
                            <td className="mono box-coord">{b.x.toFixed(2)},{b.y.toFixed(2)},{b.w.toFixed(2)},{b.h.toFixed(2)}</td>
                            <td><span className={`badge ${lv[1]}`}>{lv[0]}</span></td>
                          </tr>
                        )
                      })
                    : <tr><td colSpan={5} className="empty-row">{t('common.none')}</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card">
            <div className="card-hd"><span className="card-title">{t('upload.overviewTable')}</span></div>
            <div className="tbl-wrap">
              <table className="overview-tbl">
                <thead><tr><th>{t('upload.colFile')}</th><th>{t('upload.colTargets')}</th><th>{t('upload.colConf')}</th><th>{t('upload.colDuration')}</th><th>{t('upload.colStatus')}</th></tr></thead>
                <tbody>
                  {queue.length > 0 ? queue.map((q) => (
                    <tr key={q.id}>
                      <td>{q.name}</td>
                      <td>{q.status === 'done' ? q.boxes.length : '—'}</td>
                      <td className="mono">{q.status === 'done' ? q.conf.toFixed(2) : '—'}</td>
                      <td className="mono">{q.status === 'done' ? `${q.durationMs.toFixed(1)}ms` : '—'}</td>
                      <td>
                        <span className={`badge ${q.status === 'done' ? 'badge-green' : q.status === 'failed' ? 'badge-red' : q.status === 'recognizing' ? 'badge-blue' : 'badge-gray'}`}>
                          {q.status === 'done' ? t('upload.statusDone') : q.status === 'failed' ? t('upload.statusFailed') : q.status === 'recognizing' ? t('upload.statusRunning') : t('upload.statusQueued')}
                        </span>
                      </td>
                    </tr>
                  )) : <tr><td colSpan={5} className="empty-row">{t('common.none')}</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </div>

        {/* D 识别历史 */}
        <section className="card">
          <div className="card-hd">
            <span className="card-title">{t('upload.history')}</span>
            {viewingHistory && <span className="viewing-badge">{t('upload.viewingHistory')} · <a onClick={backToBatch}>{t('upload.backBatch')}</a></span>}
          </div>
          <div className="toolbar">
            <input type="text" className="search-input" placeholder={t('upload.searchPlaceholder')} value={kw} onChange={(e) => setKw(e.target.value)} />
            <button className="btn btn-ghost" onClick={exportCsv}>{t('upload.exportCsv')}</button>
          </div>
          <div className="tbl-wrap">
            <table>
              <thead><tr><th>{t('home.table.time')}</th><th>{t('upload.colFile')}</th><th>{t('upload.colTargets')}</th><th>{t('upload.colTop')}</th><th>{t('upload.colAction')}</th></tr></thead>
              <tbody>
                {filteredHistory.length > 0 ? filteredHistory.map((h) => (
                  <tr key={h.id}>
                    <td className="mono">{h.time}</td>
                    <td>{h.name}</td>
                    <td>{h.targets}</td>
                    <td>{t(CLASS_LABEL[h.top] ?? h.top)}</td>
                    <td><button className="btn-text" onClick={() => viewHistory(h)}>{t('upload.view')}</button></td>
                  </tr>
                )) : <tr><td colSpan={5} className="empty-row">{t('common.none')}</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      </main>

      {/* 右栏 */}
      <aside className="right-col">
        <section className="card">
          <div className="card-hd">
            <span className="card-title">{t('upload.sessionTitle')}</span>
            <span className={`status-pill ${failedCount > 0 ? 'err' : busy ? 'run' : 'ok'}`}><i className="dot" />{failedCount > 0 ? t('upload.statusFailed') : busy ? t('upload.statusRunning') : t('upload.statusReady')}</span>
          </div>
          <div className="kpi-row"><span className="kpi-label">{t('upload.sessionStatus')}</span><span className="kpi-num" id="kpiFiles">{queue.length}</span></div>
          <div className="kpi-row"><span className="kpi-label">{t('upload.sessionTargets')}</span><span className="kpi-num" id="kpiTargets">{sessionTargets}</span></div>
          <div className="kpi-row"><span className="kpi-label">{t('upload.sessionConf')}</span><span className="kpi-num" id="kpiConf">{avgConf.toFixed(2)}</span></div>
          <div className="batch-prog">
            <div className="bp-hd">
              <span>{t('upload.batchProgress')}</span>
              <span className="bp-count">{doneItems.length} / {queue.length} {t('upload.statusDone')}</span>
            </div>
            <div className="progress-bar"><div className="bar" style={{ width: `${queue.length ? (doneItems.length / queue.length) * 100 : 0}%` }} /></div>
            <div className="bp-meta">
              <span>{t('upload.elapsed')} {elapsed.toFixed(1)}s</span>
              <span>{t('upload.remain')} {remaining > 0 ? `${(remaining * (RECOG_MS / 1000)).toFixed(1)}s` : '0s'}</span>
            </div>
          </div>
        </section>

        <section className="card">
          <div className="card-hd"><span className="card-title">{t('upload.categoryAcc')}</span><span className="card-sub">{t('upload.sessionAccum')}</span></div>
          <div className="cat-list">
            {['recyclable', 'kitchen', 'harmful', 'other'].map((cat) => {
              const cnt = queue.flatMap((q) => q.boxes).filter((b) => b.cat === cat).length
              return (
                <div className="cat-row" key={cat}>
                  <i className="dot" style={{ background: { recyclable: '#3DDC84', kitchen: '#F5B841', harmful: '#FF4D4F', other: '#4C8DFF' }[cat] }} />
                  <span>{t(CLASS_LABEL[cat])}</span>
                  <b>{cnt}</b>
                </div>
              )
            })}
          </div>
        </section>

        <section className="card card-hint">
          <div className="card-hd"><span className="card-title">{t('upload.hintTitle')}</span><span className="badge badge-blue">info</span></div>
          <p className="hint-text">{t('upload.hintCard')}</p>
        </section>
      </aside>
    </div>
  )
}
