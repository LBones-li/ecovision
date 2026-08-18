import { Dropdown, Tooltip, theme as antdTheme } from 'antd'
import { DownOutlined } from '@ant-design/icons'
import { useEffect, useRef } from 'react'
import { Outlet } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { useLang, type Lang } from '@/stores/useLang'
import { useTheme } from '@/stores/useTheme'
import '@/styles/layout.css'

/** 登录 / 注册独立布局：左右分栏 5:7（左品牌区 + 右侧动态演示），还原 原型图/登录.html */
export default function AuthLayout() {
  const { t } = useTranslation()
  const { token } = antdTheme.useToken()
  const { lang, setLang } = useLang()
  const { theme: themeMode, toggle } = useTheme()
  const stageRef = useRef<HTMLDivElement>(null)

  // 动态检测演示区：2 个检测框正弦轨迹（原型 .demo-stage 还原）
  useEffect(() => {
    const stage = stageRef.current
    if (!stage) return
    let raf = 0
    const t0 = performance.now()
    const boxes: Array<{ el: HTMLDivElement; freq: number; amp: number; phase: number }> = []

    const mkBox = (cls: string, label: string, color: string) => {
      const box = document.createElement('div')
      box.className = `dbox ${cls}`
      const lab = document.createElement('span')
      lab.className = 'dbox-label'
      lab.style.background = `${color}26`
      lab.style.color = color
      lab.textContent = label
      box.appendChild(lab)
      stage.appendChild(box)
      boxes.push({ el: box, freq: 0.5 + Math.random() * 0.4, amp: 18 + Math.random() * 10, phase: Math.random() * Math.PI * 2 })
      return box
    }

    mkBox('a', 'plastic 0.94', '#3DDC84')
    mkBox('b', 'organic 0.87', '#F5B841')

    const tick = (now: number) => {
      const dt = (now - t0) / 1000
      boxes.forEach((b, i) => {
        const x = 12 + (i === 0 ? 0 : 58) + Math.sin(dt * b.freq * 2 + b.phase) * 4
        const y = 30 + Math.sin(dt * b.freq + b.phase) * b.amp / 2 + (i === 0 ? 0 : 34)
        b.el.style.left = `${x}%`
        b.el.style.top = `${y}%`
        const conf = i === 0 ? 0.94 : 0.87
        const lbl = b.el.querySelector('.dbox-label')
        if (lbl) lbl.textContent = `${i === 0 ? 'plastic' : 'organic'} ${(conf + Math.sin(dt * 2 + b.phase) * 0.02).toFixed(2)}`
      })
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      // 移除动态检测框：避免 React StrictMode 双挂载时第一次创建的 dbox 残留（静止绿框卡左上角）
      stage.querySelectorAll('.dbox').forEach((el) => el.remove())
    }
  }, [])

  return (
    <div className="auth-page">
      {/* 右上角固定工具条：语言下拉 + 主题切换（还原 原型图/登录.html .theme-toggle） */}
      <div className="auth-topbar">
        <Dropdown
          menu={{
            items: [
              { key: 'zh', label: '中文' },
              { key: 'en', label: 'English' },
            ],
            selectedKeys: [lang],
            onClick: ({ key }) => setLang(key as Lang),
          }}
          placement="bottomRight"
        >
          <button type="button" className="lang-btn">
            {lang === 'zh' ? '中文' : 'English'}
            <DownOutlined className="lang-caret" />
          </button>
        </Dropdown>
        <Tooltip title={t('topbar.theme')}>
          <button
            type="button"
            className="icon-btn"
            onClick={toggle}
            aria-label={t('topbar.theme')}
            style={{ background: token.colorBgContainer, color: token.colorTextSecondary }}
          >
            {themeMode === 'dark' ? '🌙' : '☀️'}
          </button>
        </Tooltip>
      </div>

      {/* 左品牌区（5/12） */}
      <aside className="auth-brand-side">
        <div className="brand-head">
          <span className="brand-logo">♻️</span>
          <span className="brand-name">{t('app.name')}</span>
        </div>
        <div className="demo">
          {/* 窗口卡片 + 摄像头舞台（还原 原型图/登录.html .demo-win/.demo-stage） */}
          <div className="demo-win">
            <div className="demo-stage" ref={stageRef}>
              <div className="demo-scan" />
              <div className="demo-grain" />
              <div className="demo-rec"><i />REC</div>
              <div className="demo-emoji a" style={{ left: '8%', top: '14%', animationDuration: '9s' }}>🥤</div>
              <div className="demo-emoji b" style={{ left: '68%', top: '10%', animationDuration: '13s', animationDelay: '1.2s' }}>🍌</div>
              <div className="demo-emoji a" style={{ left: '20%', top: '62%', animationDuration: '11s', animationDelay: '0.6s' }}>🔋</div>
              <div className="demo-emoji b" style={{ left: '74%', top: '58%', animationDuration: '15s', animationDelay: '2s' }}>📦</div>
              <div className="demo-cam">{t('login.cam')}</div>
              <div className="demo-hud">FPS: 32 | Latency: 28ms</div>
              {/* 检测框由 JS 动态插入（mkBox） */}
            </div>
          </div>
          <div className="demo-cap">{t('login.cap')}</div>
        </div>
        <div className="brand-metrics">
          <div className="bm-item"><b>128</b><span>{t('login.m.count')}</span></div>
          <div className="bm-item"><b>97.2</b><span>{t('login.m.conf')}</span></div>
          <div className="bm-item"><b>&lt;30</b><span>{t('login.m.lat')}</span></div>
        </div>
        <div className="brand-copy">{t('login.copy')}</div>
      </aside>

      {/* 右表单区（7/12） */}
      <main className="auth-form-side">
        <div className="auth-wrap">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
