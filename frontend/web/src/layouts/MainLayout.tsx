import {
  Button,
  Dropdown,
  Layout,
  Menu,
  Modal,
  Tooltip,
  theme as antdTheme,
  type MenuProps,
} from 'antd'
import {
  BarChartOutlined,
  DownOutlined,
  HistoryOutlined,
  HomeOutlined,
  LogoutOutlined,
  SettingOutlined,
  UploadOutlined,
  UserOutlined,
} from '@ant-design/icons'
import { useState, type ReactNode } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import { updateSettings } from '@/services/settings'
import { useAuth } from '@/stores/useAuth'
import { useLang, type Lang } from '@/stores/useLang'
import { useTheme } from '@/stores/useTheme'
import '@/styles/layout.css'

const { Header, Sider, Content } = Layout

interface NavEntry {
  key: string
  icon: ReactNode
  labelKey: string
  titleKey: string
}

/** 左侧导航 5 项：AntD 线性图标 + 文字（技术栈统一） */
const NAV: NavEntry[] = [
  { key: '/', icon: <HomeOutlined />, labelKey: 'nav.home', titleKey: 'home_title' },
  { key: '/upload', icon: <UploadOutlined />, labelKey: 'nav.upload', titleKey: 'upload_title' },
  { key: '/stats', icon: <BarChartOutlined />, labelKey: 'nav.stats', titleKey: 'stats_title' },
  {
    key: '/records',
    icon: <HistoryOutlined />,
    labelKey: 'nav.records',
    titleKey: 'records_title',
  },
  {
    key: '/settings',
    icon: <SettingOutlined />,
    labelKey: 'nav.settings',
    titleKey: 'settings_title',
  },
]

/** 全部页面标题映射（顶栏标题；不在侧边导航的页面由首页快捷入口等进入） */
const TITLES: Array<{ key: string; titleKey: string }> = [
  { key: '/', titleKey: 'home_title' },
  { key: '/realtime', titleKey: 'realtime_title' },
  { key: '/upload', titleKey: 'upload_title' },
  { key: '/dataset', titleKey: 'dataset_title' },
  { key: '/train', titleKey: 'train_title' },
  { key: '/evaluate', titleKey: 'evaluate_title' },
  { key: '/robust', titleKey: 'robust_title' },
  { key: '/stats', titleKey: 'stats_title' },
  { key: '/records', titleKey: 'records_title' },
  { key: '/logs', titleKey: 'logs_title' },
  { key: '/report', titleKey: 'report_title' },
  { key: '/settings', titleKey: 'settings_title' },
]

export default function MainLayout() {
  const { t } = useTranslation()
  const { token } = antdTheme.useToken()
  const location = useLocation()
  const navigate = useNavigate()
  const { user, isGuest, logout } = useAuth()
  const { lang, setLang } = useLang()
  const { theme: themeMode, toggle } = useTheme()

  // 顶栏主题切换：本地主题 + 登录态同步 DB pref.night_mode（与设置页开关双向一致，游客仅本地）
  const onThemeToggle = () => {
    const next = themeMode === 'dark' ? 'light' : 'dark'
    toggle()
    if (!isGuest) void updateSettings({ 'pref.night_mode': next === 'dark' }).catch(() => {})
  }

  // 侧边栏折叠态：默认展开 220px，可收为 80px 纯图标 + tooltip
  const [collapsed, setCollapsed] = useState(false)

  const activeTitle = TITLES.find((entry) => entry.key === location.pathname) ?? TITLES[0]
  const selectedKey = NAV.find((entry) => entry.key === location.pathname)?.key
  const gradient = `linear-gradient(135deg, ${token.colorPrimary}, ${token.colorWarning})`

  // 游客：设置页入口隐藏（系统设置 PRD F-18 / AC-08）
  const visibleNav = isGuest ? NAV.filter((entry) => entry.key !== '/settings') : NAV
  const menuItems: MenuProps['items'] = visibleNav.map((entry) => ({
    key: entry.key,
    icon: entry.icon,
    label: t(entry.labelKey),
  }))

  const userMenuItems: MenuProps['items'] = [
    { key: 'profile', icon: <UserOutlined />, label: t('common.profile') },
    { key: 'settings', icon: <SettingOutlined />, label: t('common.settings') },
    { type: 'divider' },
    { key: 'logout', icon: <LogoutOutlined />, label: t('common.logout'), danger: true },
  ]

  const onUserMenu: MenuProps['onClick'] = ({ key }) => {
    if (key === 'logout') {
      // 退出确认（防误触丢会话）
      Modal.confirm({
        title: t('common.confirmLogout'),
        okText: t('common.yes'),
        cancelText: t('common.no'),
        onOk: () => {
          logout()
          navigate('/login')
        },
      })
    } else if (key === 'profile') {
      navigate('/settings?anchor=account')
    } else if (key === 'settings') {
      navigate('/settings')
    }
  }

  return (
    <Layout className="app-layout">
      {isGuest && (
        <div className="guest-banner">
          <span>{t('guest.banner')}</span>
          <Button type="link" size="small" onClick={() => navigate('/login')}>
            {t('guest.goLogin')}
          </Button>
        </div>
      )}
      <Layout>
        {/* 侧边栏：AntD 标准 Sider + Menu，220 展开 / 80 折叠 */}
        <Sider
          width={220}
          collapsedWidth={80}
          collapsible
          collapsed={collapsed}
          onCollapse={setCollapsed}
          theme={themeMode === 'dark' ? 'dark' : 'light'}
          className="app-sider"
          style={{ background: token.colorBgContainer }}
        >
          <div
            className="app-brand"
            onClick={() => navigate('/')}
            title={collapsed ? t('app.name') : undefined}
          >
            <span className="nav-logo" style={{ background: gradient }}>
              ♻️
            </span>
            {!collapsed && <span className="app-brand-name">{t('app.name')}</span>}
          </div>
          <Menu
            theme={themeMode === 'dark' ? 'dark' : 'light'}
            mode="inline"
            inlineIndent={16}
            selectedKeys={selectedKey ? [selectedKey] : []}
            items={menuItems}
            onClick={({ key }) => navigate(key)}
          />
          <div className="sider-footer">
            <div
              className="sidebar-user"
              onClick={() => navigate('/settings')}
              title={collapsed ? (user?.nickname ?? t('user.guest')) : t('common.profile')}
            >
              <span className="side-avatar" style={{ background: gradient }}>
                {user?.letter ?? '客'}
              </span>
              {!collapsed && (
                <div className="side-info">
                  <b>{user?.nickname ?? t('user.guest')}</b>
                  <span>{isGuest ? t('user.guest') : t('user.operator')}</span>
                </div>
              )}
            </div>
            {!collapsed && <div className="sidebar-ver">v2.1.3</div>}
          </div>
        </Sider>
        <Layout>
          <Header className="app-header">
            <div className="tb-title">
              <small>{t('app.name')}</small>
              <h1>{t(activeTitle.titleKey)}</h1>
            </div>
            <div className="tb-actions">
              {/* 语言切换：Dropdown 按钮，按钮文案跟随当前语言（zh→中文 / en→English） */}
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
                  onClick={onThemeToggle}
                  aria-label={t('topbar.theme')}
                  style={{ background: token.colorBgContainer, color: token.colorTextSecondary }}
                >
                  {themeMode === 'dark' ? '🌙' : '☀️'}
                </button>
              </Tooltip>
              <Dropdown
                menu={{ items: userMenuItems, onClick: onUserMenu }}
                trigger={['click']}
                placement="bottomRight"
              >
                <div className="avatar-wrap">
                  <span className="avatar" style={{ background: gradient }}>
                    {user?.letter ?? '客'}
                  </span>
                </div>
              </Dropdown>
            </div>
          </Header>
          <Content className="app-content">
            <Outlet />
          </Content>
        </Layout>
      </Layout>
    </Layout>
  )
}
