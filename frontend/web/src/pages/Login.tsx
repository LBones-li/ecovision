import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { message } from 'antd'

import { useAuth } from '@/stores/useAuth'
import '@/styles/login.css'

type TabKey = 'login' | 'register'

/** 登录 / 注册 / 游客三入口（还原 原型图/登录.html，校验文案走需求原文） */
export default function Login() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { login, register, enterAsGuest } = useAuth()

  const [tab, setTab] = useState<TabKey>('login')
  const [submitting, setSubmitting] = useState(false)
  const [transition, setTransition] = useState(false)
  const tabIndRef = useRef<HTMLSpanElement>(null)

  /** 橙色切换条居中到激活 tab 正下方（还原原型 JS 动态定位，替代硬编码 left 偏移） */
  const moveTabInd = useCallback(() => {
    const ind = tabIndRef.current
    const tabsEl = ind?.parentElement
    if (!ind || !tabsEl) return
    const active = tabsEl.querySelector<HTMLElement>(`.tab[data-tab="${tab}"]`)
    if (!active) return
    const ar = active.getBoundingClientRect()
    const wr = tabsEl.getBoundingClientRect()
    ind.style.left = `${ar.left - wr.left + (ar.width - 24) / 2}px`
  }, [tab])

  useEffect(() => {
    moveTabInd()
  }, [moveTabInd])

  // 记住我：上次勾选则恢复账号密码
  useEffect(() => {
    try {
      const raw = localStorage.getItem('wv_remember')
      if (raw) {
        const saved = JSON.parse(raw) as { account?: string; password?: string; remember?: boolean }
        if (saved.remember) {
          setLoginAccount(saved.account ?? '')
          setLoginPwd(saved.password ?? '')
          setRemember(true)
        }
      }
    } catch {
      /* ignore */
    }
  }, [])

  // 登录表单
  const [loginAccount, setLoginAccount] = useState('')
  const [loginPwd, setLoginPwd] = useState('')
  const [loginErr, setLoginErr] = useState('')
  const [remember, setRemember] = useState(true)

  // 注册表单
  const [regName, setRegName] = useState('')
  const [regPwd, setRegPwd] = useState('')
  const [regPwd2, setRegPwd2] = useState('')
  const [regTerms, setRegTerms] = useState(false)
  const [regErr, setRegErr] = useState('')

  // 密码强度（0-3）
  const pwdStrength = (() => {
    let score = 0
    if (regPwd.length >= 6) score++
    if (/[A-Z]/.test(regPwd) || /[a-z]/.test(regPwd)) score++
    if (/\d/.test(regPwd) || /[^A-Za-z0-9]/.test(regPwd)) score++
    return score
  })()

  const usernameRegex = /^[A-Za-z0-9_]{3,20}$/

  const onSwitch = (key: TabKey) => {
    setTab(key)
    setLoginErr('')
    setRegErr('')
  }

  const handleLogin = async () => {
    if (submitting) return
    if (!loginAccount.trim() || !loginPwd) {
      setLoginErr(t('login.error.empty'))
      return
    }
    if (/[一-鿿]/.test(loginPwd)) {
      setLoginErr(t('login.pwdNoChinese'))
      return
    }
    setSubmitting(true)
    setLoginErr('')
    try {
      await login(loginAccount.trim(), loginPwd)
      // 记住账号密码（勾选时）
      try {
        if (remember) {
          localStorage.setItem('wv_remember', JSON.stringify({ account: loginAccount.trim(), password: loginPwd, remember: true }))
        } else {
          localStorage.removeItem('wv_remember')
        }
      } catch {
        /* ignore */
      }
      // 登录成功 → 小弹窗"登录成功"1s → 全屏品牌过渡 1.2s → 进首页
      message.success(t('login.success'), 1)
      setTimeout(() => {
        setTransition(true)
        setTimeout(() => navigate('/'), 1200)
      }, 1000)
    } catch {
      setLoginErr(t('login.error.invalid'))
    } finally {
      setSubmitting(false)
    }
  }

  const handleRegister = async () => {
    if (submitting) return
    if (!regName.trim() || !regPwd || !regPwd2) {
      setRegErr(t('register.error.empty'))
      return
    }
    if (!usernameRegex.test(regName.trim())) {
      setRegErr(t('register.error.usernameFormat'))
      return
    }
    if (regPwd.length < 6 || regPwd.length > 20) {
      setRegErr(t('register.error.passwordLength'))
      return
    }
    if (/[一-鿿]/.test(regPwd)) {
      setRegErr(t('login.pwdNoChinese'))
      return
    }
    if (regPwd !== regPwd2) {
      setRegErr(t('register.error.passwordMismatch'))
      return
    }
    if (!regTerms) {
      setRegErr(t('register.error.terms'))
      return
    }
    setSubmitting(true)
    setRegErr('')
    try {
      await register(regName.trim(), regPwd)
      // 注册成功：切登录 Tab + 预填用户名（需求：不自动登录）
      setTab('login')
      setLoginAccount(regName.trim())
      setLoginPwd('')
      setRegErr('')
    } catch {
      setRegErr(t('register.error.usernameExists'))
    } finally {
      setSubmitting(false)
    }
  }

  const onEnter = (fn: () => void) => (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') fn()
  }

  return (
    <div className="login-card-wrap">
      {transition && (
        <div className="login-transition">
          <div className="lt-logo">♻</div>
          <div className="lt-text">{t('login.welcome')}</div>
        </div>
      )}
      <div className="tabs">
        <button type="button" className={`tab ${tab === 'login' ? 'active' : ''}`} data-tab="login" onClick={() => onSwitch('login')}>
          {t('login.title')}
        </button>
        <button type="button" className={`tab ${tab === 'register' ? 'active' : ''}`} data-tab="register" onClick={() => onSwitch('register')}>
          {t('register.title')}
        </button>
        <i className="tab-ind" ref={tabIndRef} />
      </div>

      {/* 表单卡片（还原 原型图/登录.html .card：卡片背景，与页面背景区分） */}
      <div className="card">
        <div className="auth-hint" key={tab}>
          {tab === 'login' ? t('login.hint') : t('register.hint')}
        </div>

        {/* 登录面板 */}
        {tab === 'login' && (
          <div className="panel active" id="loginPanel">
          <div className={`field ${loginErr ? 'err' : ''}`} id="f-login-account">
            <div className={`inp ${loginAccount ? 'hasval' : ''}`}>
              <span className="ico">👤</span>
              <input
                type="text"
                value={loginAccount}
                placeholder={t('login.usernamePlaceholder')}
                autoComplete="username"
                onChange={(e) => { setLoginAccount(e.target.value); setLoginErr('') }}
                onKeyDown={onEnter(handleLogin)}
              />
            </div>
            <div className="hint">{loginErr}</div>
          </div>
          <div className={`field ${loginErr ? 'err' : ''}`} id="f-login-pwd">
            <div className={`inp has-eye ${loginPwd ? 'hasval' : ''}`}>
              <span className="ico">🔒</span>
              <input
                type="password"
                value={loginPwd}
                placeholder={t('login.passwordPlaceholder')}
                autoComplete="current-password"
                onChange={(e) => { setLoginPwd(e.target.value); setLoginErr('') }}
                onKeyDown={onEnter(handleLogin)}
              />
            </div>
          </div>
          <div className="row">
            <label className="check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              <span>{t('login.remember')}</span>
            </label>
          </div>
          <button type="button" className={`btn primary ${submitting ? 'loading' : ''}`} id="loginBtn" onClick={handleLogin} disabled={submitting}>
            <span className="btn-text">{t('login.submit')}</span>
            <span className="dots"><i /><i /><i /></span>
          </button>
        </div>
      )}

      {/* 注册面板 */}
      {tab === 'register' && (
        <div className="panel active" id="registerPanel">
          <div className={`field ${regErr ? 'err' : ''}`} id="f-reg-name">
            <div className={`inp ${regName ? 'hasval' : ''}`}>
              <span className="ico">👤</span>
              <input
                type="text"
                value={regName}
                placeholder={t('register.usernamePlaceholder')}
                autoComplete="username"
                onChange={(e) => { setRegName(e.target.value); setRegErr('') }}
              />
            </div>
            <div className="hint">{regErr}</div>
          </div>
          <div className={`field ${regErr ? 'err' : ''}`} id="f-reg-pwd">
            <div className={`inp has-eye ${regPwd ? 'hasval' : ''}`}>
              <span className="ico">🔒</span>
              <input
                type="password"
                value={regPwd}
                placeholder={t('register.passwordPlaceholder')}
                autoComplete="new-password"
                onChange={(e) => { setRegPwd(e.target.value); setRegErr('') }}
              />
              <div className="strength">
                <div className="strength-bar">
                  {[0, 1, 2].map((i) => (
                    <i key={i} className={i < pwdStrength ? 'on' : ''} />
                  ))}
                </div>
                <span className="strength-text">{t('register.strength')}</span>
              </div>
            </div>
            <div className="hint">{regErr}</div>
          </div>
          <div className={`field ${regErr ? 'err' : ''}`} id="f-reg-pwd2">
            <div className={`inp has-eye ${regPwd2 ? 'hasval' : ''}`}>
              <span className="ico">🔒</span>
              <input
                type="password"
                value={regPwd2}
                placeholder={t('register.confirmPlaceholder')}
                autoComplete="new-password"
                onChange={(e) => { setRegPwd2(e.target.value); setRegErr('') }}
              />
            </div>
          </div>
          <div className="field" id="f-reg-terms" style={{ marginBottom: 20 }}>
            <label className="check check-terms">
              <input type="checkbox" checked={regTerms} onChange={(e) => { setRegTerms(e.target.checked); setRegErr('') }} />
              <span>{t('register.terms')}</span>
            </label>
            <div className="hint">{regErr}</div>
          </div>
          <button type="button" className={`btn primary ${submitting ? 'loading' : ''}`} id="regBtn" onClick={handleRegister} disabled={submitting}>
            <span className="btn-text">{t('register.submit')}</span>
            <span className="dots"><i /><i /><i /></span>
          </button>
        </div>
      )}
      </div>

      {/* 表单下方辅助文字：登录/注册 Tab 双向切换（对齐原型 switch-link） */}
      <div className="switch-link">
        {tab === 'login' ? (
          <>
            {t('login.switch.noAccount')}
            <a onClick={() => onSwitch('register')}>{t('login.switch.registerNow')}</a>
          </>
        ) : (
          <>
            {t('login.switch.hasAccount')}
            <a onClick={() => onSwitch('login')}>{t('login.switch.signInNow')}</a>
          </>
        )}
      </div>

      {/* 游客入口 */}
      <button type="button" className="guest" id="guestBtn" onClick={() => { enterAsGuest(); navigate('/') }}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z" />
          <circle cx="12" cy="12" r="3" />
        </svg>
        <span>{t('login.guest')}</span>
      </button>
      <div className="guest-note">↗ {t('login.guestNote')}</div>

      <div className="secure">🛡 {t('login.secure')}</div>
    </div>
  )
}
