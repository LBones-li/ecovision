import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { Button, Input, Modal, Select, Slider, Switch, Tag, message } from 'antd'

import { useNavigate } from 'react-router-dom'

import { request } from '@/api/client'
import type { components } from '@/api/types'
import { updateSettings } from '@/services/settings'
import { useAuth } from '@/stores/useAuth'
import { useSettings } from '@/stores/useSettings'
import { useTheme } from '@/stores/useTheme'
import '@/styles/settings.css'

type SettingListData = components['schemas']['SettingList']['data']
type ProfileData = components['schemas']['ProfileData']['data']
type DevicesData = components['schemas']['DevicesData']['data']
type LoginHistoryPage = components['schemas']['LoginHistoryPage']['data']
type LogItem = components['schemas']['LogItem']

const PASSWORD_REGEX = /^[A-Za-z0-9_!@#$%^&*]{6,20}$/

/** 设置键 → i18n label key（操作日志 message 中性格式 `key:旧->新` 的显示名翻译，复用 settings.* 双语文案） */
const SETTING_LABEL_KEYS: Record<string, string> = {
  'threshold.value': 'settings.thresholdValue',
  'threshold.realtime': 'settings.thresholdRt',
  'threshold.upload': 'settings.thresholdUp',
  'realtime.fps_max': 'settings.rtFps',
  'realtime.throttle_seconds': 'settings.rtThrottle',
  'realtime.auto_start': 'settings.rtAutoStart',
  'upload.batch_max': 'settings.upBatchMax',
  'upload.auto_compress': 'settings.upAutoCompress',
  'upload.save_original': 'settings.upSaveOriginal',
  'retention.realtime_days': 'settings.histRetention',
  'retention.upload_days': 'settings.histRetention',
  'retention.auto_archive': 'settings.histAutoArchive',
  'alert.harmful': 'settings.alertHarmful',
  'alert.low_confidence_threshold': 'settings.alertLowConf',
  'pref.night_mode': 'settings.prefNight',
  'pref.refresh_interval': 'settings.prefRefresh',
  'pref.compact_mode': 'settings.prefCompact',
  'model.resolution': 'settings.resolution',
}

/** 渲染操作日志 message：解析 `key:旧->新` 中性段，按当前语言显示 label（未识别段原样返回） */
function renderLogMessage(msg: string, t: TFunction): string {
  if (!msg) return '--'
  return msg.split('；').map((seg) => {
    const m = seg.match(/^([^:]+):(.+)$/)
    if (!m) return seg
    const [, key, change] = m
    const label = t(SETTING_LABEL_KEYS[key] ?? key)
    return `${label} ${change}`
  }).join('；')
}

export default function Settings() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const setTheme = useTheme((s) => s.setTheme)

  const [settings, setSettings] = useState<Record<string, unknown>>({})
  const [profile, setProfile] = useState<ProfileData | null>(null)
  const [devices, setDevices] = useState<DevicesData['devices']>([])
  const [loginLog, setLoginLog] = useState<LoginHistoryPage['items']>([])
  const [opLog, setOpLog] = useState<LogItem[]>([])
  const [nickname, setNickname] = useState('')
  const [pwdOpen, setPwdOpen] = useState(false)
  const [pwdOld, setPwdOld] = useState('')
  const [pwdNew, setPwdNew] = useState('')
  const [pwdConfirm, setPwdConfirm] = useState('')
  const [pwdSubmitting, setPwdSubmitting] = useState(false)

  const loadAll = useCallback(async () => {
    try {
      const [settingsData, profileData] = await Promise.all([
        request<SettingListData>('/settings'),
        request<ProfileData>('/user/profile'),
      ])
      const flat: Record<string, unknown> = {}
      Object.entries(settingsData.settings).forEach(([k, v]) => { flat[k] = v.value })
      setSettings(flat)
      setProfile(profileData)
      setNickname(profileData.user.nickname ?? profileData.user.username)
      const [dev, log] = await Promise.all([
        request<DevicesData>('/user/devices'),
        request<LoginHistoryPage>('/user/login-history'),
      ])
      setDevices(dev.devices)
      setLoginLog(log.items)
      const oplog = await request<{ items: LogItem[] }>('/settings/log')
      setOpLog(oplog.items)
    } catch {
      /* 游客已由路由拦截；加载失败静默 */
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  // 头像下拉"个人中心"→ 定位到个人中心板块（?anchor=account）
  useEffect(() => {
    const anchor = new URLSearchParams(window.location.search).get('anchor')
    if (anchor === 'account') {
      document.getElementById('account-section')?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [])

  const setKey = (key: string, value: unknown) => setSettings((prev) => ({ ...prev, [key]: value }))

  const saveSettings = async () => {
    try {
      // 合并 useSettings 全局缓存（slider 值源，App 层独立加载）与本地 settings state（switch/select 值）
      const body: Record<string, unknown> = { ...useSettings.getState().values }
      for (const [k, v] of Object.entries(settings)) body[k] = v
      await request<SettingListData>('/settings', { method: 'PUT', body: JSON.stringify({ settings: body }) })
      message.success(t('settings.saved'))
      void loadAll()
    } catch (e) {
      message.error((e as Error).message)
    }
  }

  const saveNickname = async () => {
    const name = nickname.trim()
    if (!name) {
      message.error(t('settings.nicknameEmpty'))
      return
    }
    if (name.length > 20) {
      message.error(t('settings.nicknameTooLong'))
      return
    }
    try {
      await request('/user/profile', { method: 'PUT', body: JSON.stringify({ nickname: name }) })
      message.success(t('settings.nicknameUpdated'))
      void loadAll()
    } catch (e) {
      message.error((e as Error).message)
    }
  }

  // 昵称未修改 / 为空时禁用保存（originalNickname = 加载时的昵称）
  const originalNickname = profile?.user.nickname ?? profile?.user.username ?? ''

  const changePassword = async () => {
    if (!PASSWORD_REGEX.test(pwdNew)) {
      message.error(t('settings.pwdLength'))
      return
    }
    if (/[一-鿿]/.test(pwdNew)) {
      message.error(t('settings.pwdNoChinese'))
      return
    }
    if (pwdNew !== pwdConfirm) {
      message.error(t('settings.pwModal.tip'))
      return
    }
    setPwdSubmitting(true)
    try {
      await request('/user/password', { method: 'POST', body: JSON.stringify({ old_password: pwdOld, new_password: pwdNew, confirm_password: pwdConfirm }) })
      message.success(t('settings.toast.pwd'))
      setPwdOpen(false)
      setPwdOld('')
      setPwdNew('')
      setPwdConfirm('')
      // 改密后强制重新登录：后端已吊销全部设备，清本地会话 + 跳登录页
      useAuth.getState().logout()
      navigate('/login')
    } catch (e) {
      message.error((e as Error).message)
    } finally {
      setPwdSubmitting(false)
    }
  }

  const onPrefNight = (checked: boolean) => {
    setKey('pref.night_mode', checked)
    setTheme(checked ? 'dark' : 'light')
    // 即时生效（蓝色 Tag）：同步 DB + 全局缓存，避免依赖 Save 按钮
    void updateSettings({ 'pref.night_mode': checked }).catch(() => {})
    useSettings.getState().setValue('pref.night_mode', checked)
  }

  // slider 值源：useSettings store（App 层独立加载 GET /settings），fallback = DB 种子默认
  const thresholdValue = useSettings((s) => s.get<number>('threshold.value', 0.6))
  const thresholdRealtime = useSettings((s) => s.get<number>('threshold.realtime', 0.5))
  const thresholdUpload = useSettings((s) => s.get<number>('threshold.upload', 0.6))
  const fpsMax = useSettings((s) => s.get<number>('realtime.fps_max', 30))
  const lowConf = useSettings((s) => s.get<number>('alert.low_confidence_threshold', 0.6))

  const slider = (key: string, value: number, min: number, max: number, step: number) => (
    <div className="slider-cell">
      <Slider
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(v) => {
          useSettings.getState().setValue(key, v)
          setKey(key, v)
        }}
        marks={{ [min]: String(min), [max]: String(max) }}
      />
    </div>
  )

  const toggle = (key: string) => (
    <Switch checked={Boolean(settings[key])} onChange={(v) => setKey(key, v)} />
  )

  const select = (key: string, options: number[] | string[], suffix = '') => (
    <Select
      style={{ width: 120 }}
      value={String(settings[key] ?? options[0])}
      onChange={(v) => setKey(key, v)}
      options={options.map((o) => ({ value: String(o), label: `${o}${suffix}` }))}
    />
  )

  return (
    <div className="page-settings">
      <div className="settings-grid">
        <main className="col-main">
          {/* 识别参数 */}
          <div className="sec"><span className="sec-bar" />{t('settings.secConfig')}</div>
          <div className="card">
            <div className="frow"><div className="f-lab"><span>{t('settings.thresholdUnified')}</span><small>{t('settings.thresholdUnifiedDesc')}</small></div>{toggle('threshold.unified')}<Tag color="green">{t('settings.scopePersistBadge')}</Tag></div>
            <div className="frow"><div className="f-lab"><span>{t('settings.thresholdValue')}</span><small>{t('settings.thresholdValueDesc')}</small></div>{slider('threshold.value', thresholdValue, 0.1, 0.9, 0.05)}<b className="mono">{thresholdValue.toFixed(2)}</b></div>
            <div className="frow"><div className="f-lab"><span>⚡ {t('settings.thresholdRt')}</span></div>{slider('threshold.realtime', thresholdRealtime, 0.1, 0.9, 0.05)}<b className="mono">{thresholdRealtime.toFixed(2)}</b></div>
            <div className="frow"><div className="f-lab"><span>⬆ {t('settings.thresholdUp')}</span></div>{slider('threshold.upload', thresholdUpload, 0.1, 0.9, 0.05)}<b className="mono">{thresholdUpload.toFixed(2)}</b></div>
            <div className="frow"><div className="f-lab"><span>{t('settings.resolution')}</span></div>{select('model.resolution', [640, 1280, 1920])}<Tag color="gold">{t('settings.scopeSession')}</Tag></div>
          </div>

          <div className="card">
            <div className="frow"><div className="f-lab"><span>{t('settings.rtFps')}</span><small>{t('settings.rtFpsDesc')}</small></div>{slider('realtime.fps_max', fpsMax, 1, 60, 1)}<b className="mono">{fpsMax}</b></div>
            <div className="frow"><div className="f-lab"><span>{t('settings.rtThrottle')}</span><small>{t('settings.rtThrottleDesc')}</small></div>{select('realtime.throttle_seconds', [1, 3, 5])}<Tag color="green">{t('settings.scopePersistBadge')}</Tag></div>
            <div className="frow"><div className="f-lab"><span>{t('settings.rtAutoStart')}</span><small>{t('settings.rtAutoStartDesc')}</small></div>{toggle('realtime.auto_start')}</div>
          </div>

          <div className="card">
            <div className="frow"><div className="f-lab"><span>{t('settings.upBatchMax')}</span><small>{t('settings.upBatchMaxDesc')}</small></div>{select('upload.batch_max', [10, 20, 50], t('settings.unitSheet'))}</div>
            <div className="frow"><div className="f-lab"><span>{t('settings.upAutoCompress')}</span><small>{t('settings.upAutoCompressDesc')}</small></div>{toggle('upload.auto_compress')}</div>
            <div className="frow"><div className="f-lab"><span>{t('settings.upSaveOriginal')}</span><small>{t('settings.upSaveOriginalDesc')}</small></div>{toggle('upload.save_original')}</div>
          </div>

          {/* 历史与告警 */}
          <div className="sec"><span className="sec-bar" />{t('settings.secHistory')}</div>
          <div className="card">
            <div className="frow"><div className="f-lab"><span>{t('common.src.realtime')} {t('settings.histRetention')}</span></div>{select('retention.realtime_days', [30, 90, 180], t('settings.unitDay'))}</div>
            <div className="frow"><div className="f-lab"><span>{t('common.src.upload')} {t('settings.histRetention')}</span></div>{select('retention.upload_days', [30, 90, 180], t('settings.unitDay'))}</div>
            <div className="frow"><div className="f-lab"><span>{t('settings.histAutoArchive')}</span><small>{t('settings.histAutoArchiveDesc')}</small></div>{toggle('retention.auto_archive')}</div>
            <div className="frow"><div className="f-lab"><span>{t('settings.alertHarmful')}</span><small>{t('settings.alertHarmfulDesc')}</small></div>{toggle('alert.harmful')}</div>
            <div className="frow"><div className="f-lab"><span>{t('settings.alertLowConf')}</span></div>{slider('alert.low_confidence_threshold', lowConf, 0.3, 0.9, 0.05)}<b className="mono">{lowConf.toFixed(2)}</b></div>
          </div>

          {/* 系统偏好 */}
          <div className="sec"><span className="sec-bar" />{t('settings.secPref')}</div>
          <div className="card">
            <div className="frow"><div className="f-lab"><span>{t('settings.prefNight')}</span><small>{t('settings.prefNightDesc')}</small></div><Switch checked={Boolean(settings['pref.night_mode'])} onChange={onPrefNight} /><Tag color="blue">{t('settings.scopeImmediate')}</Tag></div>
            <div className="frow"><div className="f-lab"><span>{t('settings.prefRefresh')}</span><small>{t('settings.prefRefreshDesc')}</small></div>{select('pref.refresh_interval', [15, 30, 60], t('settings.unitSec'))}</div>
            <div className="frow"><Button type="primary" onClick={saveSettings}>{t('settings.saved')}</Button></div>
          </div>

          {/* 个人中心 */}
          <div className="sec"><span className="sec-bar" />{t('settings.secAccount')}</div>
          <div className="card" id="account-section">
            <div className="profile-head">
              <div className="avatar64">{(profile?.user.nickname ?? profile?.user.username ?? 'U')[0].toUpperCase()}</div>
              <div className="profile-main">
                <div className="account-line">
                  <span className="acct-label">{t('settings.account')}</span>
                  <span className="acct-value">{profile?.user.username}</span>
                </div>
                <div className="nick-row">
                  <span className="nick-label">{t('settings.nicknameLabel')}</span>
                  <Input size="small" value={nickname} onChange={(e) => setNickname(e.target.value)} style={{ width: 180 }} />
                  <Button size="small" onClick={saveNickname} disabled={!nickname.trim() || nickname.trim() === originalNickname}>{t('settings.saved')}</Button>
                </div>
                <div className="identity">⚡ {t('settings.identity.op')}</div>
              </div>
            </div>
            <div className="mini-kpis">
              <div className="mini-kpi"><span>{t('settings.kpi.recog')}</span><b>{profile?.metrics.total_records ?? 0}</b></div>
              <div className="mini-kpi"><span>{t('settings.kpi.batches')}</span><b>{profile?.metrics.upload_batches ?? 0}</b></div>
              <div className="mini-kpi"><span>{t('settings.kpi.exports')}</span><b>{profile?.metrics.report_exports ?? 0}</b></div>
              <div className="mini-kpi"><span>{t('settings.kpi.days')}</span><b>{profile?.metrics.active_days ?? 0}</b></div>
            </div>
            <div className="frow">
              <div className="f-lab"><span>{t('settings.secLoginPwd')}</span><small>{t('settings.secLoginPwdDesc')}</small></div>
              <Button onClick={() => setPwdOpen(true)}>{t('settings.secChange')}</Button>
            </div>
          </div>

          <div className="card">
            <div className="card-hd"><span className="card-title">{t('settings.secDevices')}</span></div>
            {devices.filter((d) => d.is_current).map((d) => (
              <div className="dev-row" key={d.device_token}>
                <div><b>{t('common.deviceLocal')}</b><span className="dev-os">{d.device_os ?? ''}</span></div>
                <Tag color="green">{t('settings.currentDevice')}</Tag>
              </div>
            ))}
          </div>

          <div className="card">
            <div className="card-hd"><span className="card-title">{t('settings.loginLog')}</span></div>
            {loginLog.map((l) => (
              <div className="log-row" key={l.id}>
                <span className="mono">{l.login_at?.slice(0, 16).replace('T', ' ')}</span>
                <span>{l.device_name}</span>
                <span>{l.ip_location ?? '--'}</span>
                <Tag color={l.status === 'success' ? 'green' : 'red'}>{l.status === 'success' ? t('settings.loginLogOk') : t('settings.loginLogFail')}</Tag>
              </div>
            ))}
          </div>
        </main>

        {/* 右栏 */}
        <aside className="col-side">
          <div className="card">
            <div className="card-hd"><span className="card-title">{t('settings.scopeTitle')}</span></div>
            <div className="scope-row"><Tag color="gold">{t('settings.scopeSession')}</Tag><span>{t('settings.scopePersist')}</span></div>
          </div>
          <div className="card">
            <div className="card-hd"><span className="card-title">{t('settings.logTitle')}</span></div>
            {opLog.map((l) => (
              <div className="log-item" key={l.id}>
                <span className="mono">{l.created_at?.slice(11, 19)}</span>
                <Tag color={l.op_type === 'settings' ? 'orange' : 'blue'}>{l.op_type === 'settings' ? t('settings.logBadge.settings') : t('settings.logBadge.account')}</Tag>
                <span>{renderLogMessage(l.message, t)}</span>
              </div>
            ))}
          </div>
        </aside>
      </div>

      {/* 改密 Modal */}
      <Modal
        open={pwdOpen}
        title={t('settings.pwModal.title')}
        onCancel={() => setPwdOpen(false)}
        onOk={changePassword}
        confirmLoading={pwdSubmitting}
        okText={t('settings.pwModal.submit')}
        cancelText={t('settings.pwModal.cancel')}
      >
        <div className="frow"><span>{t('settings.pwModal.old')}</span><Input.Password value={pwdOld} onChange={(e) => setPwdOld(e.target.value)} placeholder={t('settings.pwModal.oldPh')} /></div>
        <div className="frow"><span>{t('settings.pwModal.new')}</span><Input.Password value={pwdNew} onChange={(e) => setPwdNew(e.target.value)} placeholder={t('settings.pwModal.newPh')} /></div>
        <div className="frow"><span>{t('settings.pwModal.confirm')}</span><Input.Password value={pwdConfirm} onChange={(e) => setPwdConfirm(e.target.value)} placeholder={t('settings.pwModal.confirmPh')} /></div>
      </Modal>
    </div>
  )
}
