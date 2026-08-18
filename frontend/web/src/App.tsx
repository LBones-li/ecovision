import { useEffect } from 'react'
import { App as AntApp, ConfigProvider } from 'antd'
import enUS from 'antd/locale/en_US'
import zhCN from 'antd/locale/zh_CN'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from 'react-router-dom'

import ThemeBridge from '@/components/ThemeBridge'
import { router } from '@/router'
import { useLang } from '@/stores/useLang'
import { useSettings } from '@/stores/useSettings'
import { useTheme } from '@/stores/useTheme'
import { useAuth } from '@/stores/useAuth'
import { antdDarkConfig, antdLightConfig } from '@/theme'

import '@/i18n'

const queryClient = new QueryClient()

export default function App() {
  const lang = useLang((s) => s.lang)
  const themeMode = useTheme((s) => s.theme)
  const isGuest = useAuth((s) => s.isGuest)
  const loadSettings = useSettings((s) => s.load)

  // 登录态拉取全量设置（游客跳过：GET /settings 需登录）
  useEffect(() => {
    if (!isGuest) void loadSettings()
  }, [isGuest, loadSettings])

  return (
    <ConfigProvider
      locale={lang === 'zh' ? zhCN : enUS}
      theme={themeMode === 'dark' ? antdDarkConfig : antdLightConfig}
    >
      <AntApp>
        {/* token → CSS 变量桥接：使自定义样式跟随主题 */}
        <ThemeBridge />
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  )
}
