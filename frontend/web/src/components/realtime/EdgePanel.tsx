/**
 * 边缘节点面板（边缘计算-PRD 3.2，阶段一模拟数据源，阶段二接 /edge/status）。
 * 与实时检测双向联动：detecting → 识别中 + CPU/内存/温度随负载 + 延迟=实时推理耗时；否则空闲基线。
 * 延迟区域为 0-60ms 仪表条：刻度常驻、橙色条空闲停 0、识别中按实时延迟跳动。
 */

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

interface EdgePanelProps {
  /** 实时检测运行态（与中央大圆状态共享） */
  detecting: boolean
  /** 实时推理耗时 ms（识别中面板延迟） */
  inferenceMs: number | null
}

/** 延迟仪表刻度上限（ms）：0-60 常驻刻度尺 */
const LATENCY_MAX = 60

const IDLE = { cpu: 20, mem: 45, temp: 42, queue: 0 }

export default function EdgePanel({ detecting, inferenceMs }: EdgePanelProps) {
  const { t } = useTranslation()
  const [cpu, setCpu] = useState(IDLE.cpu)
  const [mem, setMem] = useState(IDLE.mem)
  const [temp, setTemp] = useState(IDLE.temp)
  const [queue, setQueue] = useState(IDLE.queue)

  // 负载模拟（1s 一个点；识别中随负载波动，空闲回落基线）
  useEffect(() => {
    const tick = () => {
      if (detecting) {
        setCpu((prev) => Math.min(95, prev + Math.round(Math.random() * 4 - 1)))
        setMem((prev) => Math.min(90, prev + Math.round(Math.random() * 3 - 0.5)))
        setTemp((prev) => Math.min(70, prev + Math.round(Math.random() * 2 - 0.2)))
        setQueue(Math.floor(Math.random() * 3))
      } else {
        // 未识别：负载回落基线（固定值，值不变不触发重渲染）
        setCpu(IDLE.cpu)
        setMem(IDLE.mem)
        setTemp(IDLE.temp)
        setQueue(IDLE.queue)
      }
    }
    tick()
    const id = window.setInterval(tick, 1000)
    return () => window.clearInterval(id)
  }, [detecting])

  // 延迟仪表条：空闲停 0，识别中按 实时延迟/60 跳动
  const latencyPct = detecting ? Math.min(100, Math.max(0, ((inferenceMs ?? 0) / LATENCY_MAX) * 100)) : 0

  return (
    <div className="edge-panel">
      <div className="edge-head">
        <span className="node-name">Edge-Nano-01</span>
        <span className={`node-status ${detecting ? 'run' : 'idle'}`}>
          <i className="dot" />
          {detecting ? t('home.edge.recognizing') : t('home.edge.idle')}
        </span>
      </div>
      <div className="node-meta">
        <div><span>{t('home.edge.heartbeat')}</span><b className="hb-dot" /></div>
        <div><span>{t('home.edge.queue')}</span><b>{queue}</b></div>
        <div><span>{t('home.edge.temp')}</span><b>{temp.toFixed(0)}°C</b></div>
      </div>
      <div className="bar-row"><span>CPU</span><div className="bar"><i style={{ width: `${cpu}%` }} /></div><b>{cpu}%</b></div>
      <div className="bar-row"><span>{t('home.edge.memory')}</span><div className="bar"><i style={{ width: `${mem}%` }} /></div><b>{mem}%</b></div>
      <div className="lat-wrap">
        <div className="lat-head">
          <span>{t('home.edge.latency')}</span>
          <b className="lat-val">{detecting ? `${(inferenceMs ?? 0).toFixed(1)}ms` : '--'}</b>
        </div>
        <div className="lat-meter">
          <i className="lat-fill" style={{ width: `${latencyPct}%` }} />
        </div>
        <div className="lat-scale"><span>0</span><span>15</span><span>30</span><span>45</span><span>60</span></div>
      </div>
    </div>
  )
}
