import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Modal } from 'antd'

import { ApiError, request } from '@/api/client'
import type { components } from '@/api/types'
import { REALTIME_CLOSE_TEXT, frameMessage, realtimeUrl, type RealtimeDownstream } from '@/api/ws'
import DonutChart from '@/components/charts/DonutChart'
import HourlyBarChart, { type HourSlot } from '@/components/charts/HourlyBarChart'
import MetricSpark from '@/components/charts/MetricSpark'
import RobustRing from '@/components/charts/RobustRing'
import DetectionCanvas from '@/components/realtime/DetectionCanvas'
import EdgePanel from '@/components/realtime/EdgePanel'
import { captureJpeg, useCamera } from '@/hooks/useCamera'
import { useRealtime, type RealtimeStatus } from '@/hooks/useWebSocket'
import { useAuth } from '@/stores/useAuth'
import { useSettings } from '@/stores/useSettings'
import '@/styles/home.css'

type StatsData = components['schemas']['StatsSummary']['data']
type EvalData = components['schemas']['EvaluationSnapshotData']['data']
type RobustData = components['schemas']['RobustRunData']['data']
type LogSummaryData = components['schemas']['LogSummaryData']['data']
type Detection = components['schemas']['Detection']
type SessionStartData = components['schemas']['SessionStartData']['data']

/** 类别固定色（BR-07：可回收绿/厨余黄/有害红/其他蓝） */
const CLASS_COLORS: Record<string, string> = {
  'recyclable waste': '#3DDC84',
  'kitchen waste': '#F5B841',
  'hazardous waste': '#FF4D4F',
  'other waste': '#4C8DFF',
}

const CLASS_LABEL: Record<string, string> = {
  'recyclable waste': 'class.recyclable',
  'kitchen waste': 'class.kitchen',
  'hazardous waste': 'class.hazardous',
  'other waste': 'class.other',
}

const RUN_DEVICE = 'Edge-Nano-01'
const FRAME_INTERVAL_MS = 100 // ~10fps 帧上行（PRD F-07）
const SESSION_WARN_SECONDS = 45

interface RecentRow {
  time: string
  cat: string
  conf: number
  status: 'ok' | 'run' | 'err'
}

/** 北京时间（固定 UTC+8，不受本机时区影响） */
function beijingParts() {
  return new Date(Date.now() + new Date().getTimezoneOffset() * 60000 + 8 * 3600000)
}

const confColor = (c: number) => (c >= 0.9 ? '#3DDC84' : c >= 0.8 ? '#F5B841' : '#FF4D4F')

const statusText: Record<RecentRow['status'], string> = {
  ok: 'common.status.normal',
  run: 'common.status.recognizing',
  err: 'common.status.alert',
}

function fmtDuration(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

/** 首页（还原 原型图/首页.html，8:4 网格；阶段 6 补 B 实时检测窗口 + 边缘面板） */
export default function Home() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const isGuest = useAuth((s) => s.isGuest)
  const token = useAuth((s) => s.user?.token)
  const user = useAuth((s) => s.user)
  // 设置项（登录态从 DB 读；游客 / 未加载回退默认）
  const settingsLoaded = useSettings((s) => s.loaded)
  const autoStart = useSettings((s) => s.get<boolean>('realtime.auto_start', false))
  const refreshSec = useSettings((s) => s.get<number>('pref.refresh_interval', 30))
  const refreshMs = (Number(refreshSec) || 30) * 1000
  const autoStartedRef = useRef(false)

  // 登录欢迎条：登录用户进首页顶部提示（约 3.5s 自动滑出）
  const [welcomeVisible, setWelcomeVisible] = useState(false)
  useEffect(() => {
    if (isGuest) return
    setWelcomeVisible(true)
    const id = setTimeout(() => setWelcomeVisible(false), 3500)
    return () => clearTimeout(id)
  }, [isGuest])

  const [stats, setStats] = useState<StatsData | null>(null)
  const [beijing, setBeijing] = useState<{ time: string; date: string; secPct: number }>({
    time: '--:--:--',
    date: '----',
    secPct: 0,
  })
  const [recent, setRecent] = useState<RecentRow[]>([])

  // ===== 实时检测（阶段 6）=====
  const [detecting, setDetecting] = useState(false)
  const [evalData, setEvalData] = useState<EvalData | null>(null)
  const [logSummary, setLogSummary] = useState<LogSummaryData | null>(null)
  const [robust, setRobust] = useState<RobustData | null>(null)
  const [wsEnabled, setWsEnabled] = useState(false)
  const [sessionId, setSessionId] = useState<number | null>(null)
  const [detections, setDetections] = useState<Detection[]>([])
  const [fps, setFps] = useState<number | null>(null)
  const [inferenceMs, setInferenceMs] = useState<number | null>(null)
  const [targetCount, setTargetCount] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const [chips, setChips] = useState<Record<string, number>>({})
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const capRef = useRef<HTMLCanvasElement>(null)
  const frameSeqRef = useRef(0)
  const sessionIdRef = useRef<number | null>(null)
  const { active: camActive, start: camStart, stop: camStop } = useCamera()

  // 时钟（1s，BR-03）
  useEffect(() => {
    const tick = () => {
      const u = beijingParts()
      const hh = String(u.getHours()).padStart(2, '0')
      const mm = String(u.getMinutes()).padStart(2, '0')
      const ss = String(u.getSeconds()).padStart(2, '0')
      setBeijing({
        time: `${hh}:${mm}:${ss}`,
        date: `${u.getFullYear()}-${String(u.getMonth() + 1).padStart(2, '0')}-${String(u.getDate()).padStart(2, '0')} ${new Intl.DateTimeFormat(i18n.language.startsWith('zh') ? 'zh-CN' : 'en-US', { weekday: 'long' }).format(u)}`,
        secPct: (u.getSeconds() / 60) * 100,
      })
    }
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [])

  // 指标/图表（30s，BR-03）
  const loadStats = useCallback(async () => {
    try {
      const data = await request<StatsData>('/stats/summary')
      setStats(data)
      if (data.recent_records?.length) {
        setRecent(
          data.recent_records.slice(0, 5).map((r) => ({
            time: (r.created_at ?? '').slice(11, 19),
            cat: r.top_class ?? '',
            conf: r.confidence ?? 0,
            status: (r.status === 'alert' ? 'err' : r.status === 'low_confidence' ? 'run' : 'ok') as RecentRow['status'],
          })),
        )
      }
    } catch {
      /* 静默：无后端时显示 -- */
    }
  }, [])
  useEffect(() => {
    void loadStats()
    const id = setInterval(loadStats, refreshMs)
    return () => clearInterval(id)
  }, [loadStats, refreshMs])

  // 健康卡：评估快照 + 日志聚合（30s 轮询）
  const loadHealth = useCallback(async () => {
    try {
      const [ev, logs] = await Promise.all([
        request<EvalData>('/evaluate/snapshot'),
        request<LogSummaryData>('/logs/summary'),
      ])
      setEvalData(ev)
      setLogSummary(logs)
    } catch {
      /* 静默 */
    }
  }, [])
  useEffect(() => {
    void loadHealth()
    const id = setInterval(loadHealth, refreshMs)
    return () => clearInterval(id)
  }, [loadHealth, refreshMs])

  // 鲁棒性：挂载时跑一次（GPU 推理，不进 30s 轮询）
  useEffect(() => {
    let cancelled = false
    request<RobustData>('/robust/run', { method: 'POST', body: JSON.stringify({ image_count: 10 }) })
      .then((d) => { if (!cancelled) setRobust(d) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [])

  // 会话时长计时（识别运行中，1s）
  useEffect(() => {
    if (!detecting) return
    setElapsed(0)
    const id = setInterval(() => setElapsed((v) => v + 1), 1000)
    return () => clearInterval(id)
  }, [detecting])

  // 卸载清理：停会话
  useEffect(() => {
    return () => {
      if (sessionIdRef.current) {
        void request('/detect/session/stop', {
          method: 'POST',
          body: JSON.stringify({ session_id: sessionIdRef.current }),
        }).catch(() => {})
      }
    }
  }, [])

  const handleMessage = useCallback((msg: RealtimeDownstream) => {
    if (msg.type === 'pong') return
    if (msg.type === 'degraded') {
      setStatusMsg(t('home.rec.degraded'))
      return
    }
    if (msg.error) {
      setStatusMsg(msg.error)
      return
    }
    if (msg.frame_id != null) {
      setFps(msg.fps ?? null)
      setInferenceMs(msg.inference_time_ms ?? null)
      setDetections(msg.detections ?? [])
      if (msg.counts) {
        setChips((prev) => {
          const next = { ...prev }
          for (const [cls, count] of Object.entries(msg.counts ?? {})) {
            next[cls] = (next[cls] ?? 0) + count
          }
          return next
        })
        setTargetCount((prev) => prev + (msg.detections?.length ?? 0))
      }
    }
  }, [t])

  const stopRealtime = useCallback(() => {
    setWsEnabled(false)
    setDetecting(false)
    camStop()
    if (sessionIdRef.current) {
      void request('/detect/session/stop', {
        method: 'POST',
        body: JSON.stringify({ session_id: sessionIdRef.current }),
      }).catch(() => {})
      sessionIdRef.current = null
    }
    setSessionId(null)
    setDetections([])
    setFps(null)
    setInferenceMs(null)
    setTargetCount(0)
    setElapsed(0)
    setChips({})
    setStatusMsg(null)
    if (videoRef.current) videoRef.current.srcObject = null
  }, [camStop])

  const handleStatus = useCallback((status: RealtimeStatus) => {
    if (status.state === 'reconnecting') {
      setStatusMsg(t('home.rec.reconnect'))
      return
    }
    if (status.code) {
      const text = REALTIME_CLOSE_TEXT[status.code]
      if (text) {
        setStatusMsg(text)
        if (status.code === 4400) {
          // 会话到上限，服务端关闭 → 自动停
          stopRealtime()
        }
      }
    }
  }, [t, stopRealtime])

  const url = sessionId ? realtimeUrl(sessionId, token) : ''
  const { send } = useRealtime({
    url,
    enabled: wsEnabled,
    onMessage: handleMessage,
    onStatus: handleStatus,
  })

  // 帧上行循环（识别运行 + 相机已启 + WS 已开，~10fps）
  useEffect(() => {
    if (!detecting || !camActive || !wsEnabled || !sessionId) return
    const video = videoRef.current
    const cap = capRef.current
    let raf = 0
    let last = 0
    const loop = (ts: number) => {
      if (ts - last >= FRAME_INTERVAL_MS && video && cap) {
        last = ts
        const jpeg = captureJpeg(video, cap, 0.75)
        if (jpeg) send(frameMessage(frameSeqRef.current++, jpeg))
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [detecting, camActive, wsEnabled, sessionId, send])

  const startRealtime = useCallback(async () => {
    if (detecting) return
    // 启动：会话 → 相机 → WS
    setDetecting(true)
    setStatusMsg(null)
    try {
      const data = await request<SessionStartData>('/detect/session/start', {
        method: 'POST',
        body: JSON.stringify({ run_device: RUN_DEVICE }),
      })
      sessionIdRef.current = data.session_id
      setSessionId(data.session_id)
    } catch (e) {
      setDetecting(false)
      setStatusMsg(e instanceof ApiError ? e.message : t('home.rec.sessionEnd'))
      return
    }
    const stream = await camStart()
    if (!stream) {
      // 相机不可用 → 回滚会话
      setDetecting(false)
      setStatusMsg(t('home.rec.cameraError'))
      if (sessionIdRef.current) {
        void request('/detect/session/stop', {
          method: 'POST',
          body: JSON.stringify({ session_id: sessionIdRef.current }),
        }).catch(() => {})
        sessionIdRef.current = null
      }
      setSessionId(null)
      return
    }
    if (videoRef.current) {
      videoRef.current.srcObject = stream
      void videoRef.current.play()
    }
    setWsEnabled(true)
  }, [detecting, camStart, t])

  // 登录用户设置 realtime.auto_start 开 → 进首页自动开始实时（仅一次；settingsLoaded 保证先读到 DB 值）
  useEffect(() => {
    if (isGuest || !settingsLoaded || !autoStart || autoStartedRef.current) return
    autoStartedRef.current = true
    void startRealtime()
  }, [isGuest, settingsLoaded, autoStart, startRealtime])

  const onMainCircle = useCallback(() => {
    if (isGuest) return
    if (detecting) {
      stopRealtime()
      return
    }
    // 实时识别会开摄像头 + 建会话：先确认再开始
    Modal.confirm({
      title: t('home.rec.confirmStart'),
      okText: t('common.yes'),
      cancelText: t('common.no'),
      onOk: () => void startRealtime(),
    })
  }, [isGuest, detecting, stopRealtime, startRealtime, t])

  const onQuickNav = (path: string) => {
    if (isGuest) {
      navigate('/login')
      return
    }
    navigate(path)
  }

  const hourSlots: HourSlot[] =
    stats?.today_hourly_classes?.map((h) => ({ hour: h.hour ?? 0, counts: h.counts ?? {} })) ?? []
  const currentHour = beijingParts().getHours()

  // useMemo 稳定引用：避免每秒 tick re-render 使 DonutChart 扫掠动画反复重播
  const weekSegments = useMemo(
    () =>
      Object.entries(stats?.class_counts ?? {}).map(([cls, cnt]) => ({
        label: CLASS_LABEL[cls] ?? cls,
        value: cnt ?? 0,
        color: CLASS_COLORS[cls] ?? '#8A8A93',
      })),
    [stats?.class_counts],
  )
  const weekTotal = weekSegments.reduce((a, s) => a + s.value, 0)

  const levelTotal = ((logSummary?.levels?.ERROR ?? 0) + (logSummary?.levels?.WARN ?? 0) + (logSummary?.levels?.INFO ?? 0) + (logSummary?.levels?.DEBUG ?? 0)) || 1
  const levelPct = (n?: number) => Math.round(((n ?? 0) / levelTotal) * 100)

  return (
    <>
      {welcomeVisible && !isGuest && (
        <div className="welcome-banner" role="status">
          {t('home.welcome', { name: user?.nickname ?? user?.username ?? '' })}
        </div>
      )}
      <div className="home-grid">
        {/* ===== 左列（8） ===== */}
      <section className="col-left">
        {/* A 指标卡 ×4 */}
        <div className="metric-row">
          <div className="card metric">
            <div className="m-top"><span className="m-label">{t('home.todayCount')}</span><span className="badge up">+12.4%</span></div>
            <div className="m-value">{stats?.today_record_count ?? '--'}</div>
            <MetricSpark data={[18, 26, 15, 33, 22, 29, 42]} color="#E8542F" />
          </div>
          <div className="card metric">
            <div className="m-top"><span className="m-label">{t('home.avgConfidence')}</span><span className="badge up">+0.8%</span></div>
            <div className="m-value">{(stats?.average_confidence ?? 0) > 0 ? Math.round((stats?.average_confidence ?? 0) * 100) : '--'}<span className="u">%</span></div>
            <MetricSpark data={[86, 88, 87, 89, 90, 88, 91]} color="#3DDC84" />
          </div>
          <div className="card metric clock-card">
            <div className="m-top"><span className="m-label">{t('home.beijingTime')}</span><span className="badge info">{t('common.src.realtime')}</span></div>
            <div className="m-value clock">{beijing.time}</div>
            <div className="clock-foot">
              <div className="m-date">{beijing.date}</div>
              <div className="sec-bar"><i style={{ width: `${beijing.secPct}%` }} /></div>
            </div>
          </div>
          <div className="card metric">
            <div className="m-top"><span className="m-label">{t('home.realtimeFps')}</span><span className="badge up">+5.2</span></div>
            <div className="m-value">{detecting ? (fps?.toFixed(0) ?? '--') : '--'}<span className="u">fps</span></div>
            <MetricSpark data={[12, 14, 15, 13, 15, 16, 15]} color="#4C8DFF" />
          </div>
        </div>

        {/* B 实时检测窗口（阶段 6） */}
        <div className="card">
          <div className="card-head"><h2>{t('home.rec.rec')} · {t('home.rec.start')}</h2></div>
          <div className="detect-window">
            <video ref={videoRef} playsInline muted />
            {detecting && <DetectionCanvas detections={detections} />}
            {detecting && <div className="rec"><span className="rec-dot" />{t('home.rec.rec')}</div>}
            <div className="hud">{fps?.toFixed(1) ?? '--'} FPS · {inferenceMs?.toFixed(1) ?? '--'} ms</div>
            {detecting && <div className="scanline" />}
            {statusMsg && <div className="rec-tip warn">{statusMsg}</div>}
            <canvas ref={capRef} style={{ display: 'none' }} />
          </div>
          <div className="chips">
            {Object.entries(CLASS_LABEL).map(([cls, label]) => (
              <span className="chip" key={cls}><i style={{ background: CLASS_COLORS[cls] }} />{t(label)}<b>{chips[cls] ?? 0}</b></span>
            ))}
          </div>
          <div className="rec-metrics">
            <div className="rec-metric"><span className="rm-label">{t('home.rec.fps')}</span><span className="rm-value">{fps?.toFixed(1) ?? '--'}</span></div>
            <div className="rec-metric"><span className="rm-label">{t('home.rec.avgMs')}</span><span className="rm-value">{inferenceMs?.toFixed(1) ?? '--'}ms</span></div>
            <div className="rec-metric"><span className="rm-label">{t('home.rec.targets')}</span><span className="rm-value">{targetCount}</span></div>
            <div className="rec-metric"><span className="rm-label">{t('home.rec.duration')}</span><span className="rm-value">{fmtDuration(elapsed)}</span></div>
          </div>
          {detecting && elapsed >= SESSION_WARN_SECONDS && <div className="rec-tip warn">⚠ {t('home.rec.sessionEnd')}</div>}
        </div>

        {/* C 柱状图指标分析 */}
        <div className="card">
          <div className="card-head">
            <h2>{t('home.hourlyTitle')}</h2>
            <span className="sub">{t('home.todayTotal')} {stats?.today_record_count ?? 0} {t('home.times')}</span>
          </div>
          <HourlyBarChart data={hourSlots} colors={CLASS_COLORS} currentHour={currentHour} />
          <div className="bar-legend">
            {Object.entries(CLASS_LABEL).map(([cls, label]) => (
              <span key={cls} className="lg-item"><i style={{ background: CLASS_COLORS[cls] }} />{t(label)}<b>{stats?.class_counts?.[cls] ?? 0}</b></span>
            ))}
            <span className="now-tip">{t('home.clock.currentHour')}</span>
          </div>
        </div>

        {/* D 快捷入口（中央大圆：idle 灰环 / 运行橙呼吸） */}
        <div className="card">
          <div className="card-head"><h2>{t('home.quickEntry')}</h2></div>
          <div className="quick-stage">
            <button className="qc-btn qc-up" onClick={() => onQuickNav('/upload')}><span className="qc-ico">⬆️</span>{t('nav.upload')}</button>
            <button className="qc-btn qc-train" onClick={() => onQuickNav('/stats')}><span className="qc-ico">📊</span>{t('nav.stats')}</button>
            <button className="qc-btn qc-eval" onClick={() => onQuickNav('/records')}><span className="qc-ico">🕘</span>{t('nav.records')}</button>
            <button className="qc-btn qc-report" onClick={() => onQuickNav('/settings')}><span className="qc-ico">⚙️</span>{t('nav.settings')}</button>
            <button className={`qc-main ${detecting ? 'running' : 'idle'}`} onClick={onMainCircle}>
              <span className="big-ico">{detecting ? '⏹' : '▶'}</span>
              <span>{detecting ? t('home.rec.stop') : t('home.rec.start')}</span>
            </button>
          </div>
        </div>

        {/* E 最近识别记录流 */}
        <div className="card">
          <div className="card-head"><h2>{t('home.recentRecords')}</h2><a className="link" onClick={() => navigate('/records')}>{t('home.viewAll')} →</a></div>
          <div className="recent-table">
            <div className="rt-head"><span>{t('home.table.time')}</span><span>{t('home.table.cat')}</span><span>{t('home.table.conf')}</span><span>{t('home.table.status')}</span></div>
            <div className="rt-body">
              {recent.map((r, i) => (
                <div className="rt-row" key={i}>
                  <span className="rt-time">{r.time}</span>
                  <span className="rt-cat"><i style={{ background: CLASS_COLORS[r.cat] ?? '#8A8A93' }} />{t(CLASS_LABEL[r.cat] ?? 'common.unknown')}</span>
                  <span className="rt-conf" style={{ color: confColor(r.conf) }}>{(r.conf * 100).toFixed(0)}%</span>
                  <span className={`rt-status s-${r.status}`}>{t(statusText[r.status])}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* ===== 右列（4） ===== */}
      <aside className="col-right">
        {/* F 边缘节点面板（阶段 6，模拟数据源 + 联动） */}
        <div className="card">
          <div className="card-head"><h2>{t('home.edge.title')}</h2></div>
          <EdgePanel detecting={detecting} inferenceMs={inferenceMs} />
        </div>

        {/* G 本周识别构成环形 */}
        <div className="card">
          <div className="card-head"><h2>{t('home.weekComposition')}</h2></div>
          <div className="ring-wrap">
            <DonutChart segments={weekSegments} centerValue={weekTotal} centerLabel={t('home.weekTotal')} />
          </div>
          <div className="donut-legend">
            {weekSegments.map((s) => (
              <div key={s.label} className="dl-item"><i style={{ background: s.color }} /><span>{t(s.label)}</span><b>{s.value}</b></div>
            ))}
          </div>
        </div>

        {/* H 系统健康卡 */}
        <div className="card">
          <div className="card-head"><h2>{t('home.systemHealth')}</h2></div>
          <div className="alarm-row"><span>⚠ {t('home.todayAlerts')}</span><b className="red-num">{logSummary?.errors_today ?? 0}</b></div>
          <div className="ld-title">{t('home.logLevels')}</div>
          {(['ERROR', 'WARN', 'INFO'] as const).map((lv) => (
            <div className="ld-row" key={lv}>
              <span>{lv}</span>
              <div className="bar"><i style={{ width: `${levelPct(logSummary?.levels?.[lv])}%`, background: lv === 'ERROR' ? '#FF4D4F' : lv === 'WARN' ? '#F5B841' : '#4C8DFF' }} /></div>
              <b>{logSummary?.levels?.[lv] ?? 0}</b>
            </div>
          ))}
          <div className="health-bottom">
            <div className="ring-sm"><RobustRing value={robust ? Math.round(robust.overall_accuracy * 100) : 0} /></div>
            <div className="health-text">
              <span>{t('home.health.robustRate')}</span>
              <span>mAP50 <b className="map50">{evalData?.mAP50 != null ? evalData.mAP50.toFixed(4) : '--'}</b></span>
            </div>
          </div>
          <div className="env-info">
            <div><span>{t('home.health.disk')}</span><b>62%</b></div>
            <div><span>{t('home.health.uptime')}</span><b>--</b></div>
            <div><span>{t('home.health.firmware')}</span><b>v2.1.3</b></div>
          </div>
        </div>

        {/* 游客提示：操作锁定 */}
        {isGuest && (
          <div className="guest-lock">
            <span>🔒 {t('guest.banner')}</span>
            <button onClick={() => navigate('/login')}>{t('guest.goLogin')}</button>
          </div>
        )}
      </aside>
    </div>
    </>
  )
}
