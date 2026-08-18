import { useEffect } from 'react'
import { theme as antdTheme } from 'antd'

/**
 * 主题桥接：将 AntD token 同步为全局 CSS 自定义变量（--colorXxx）。
 * 自定义样式文件（layout/home/upload/login.css）均通过 var(--colorXxx) 取色，
 * 而 AntD 默认不输出 CSS 变量；此组件在 ConfigProvider 内读取 useToken，
 * setProperty 到 documentElement，使自定义样式跟随深/浅主题。
 */
const VAR_NAMES = [
  'colorBgContainer',
  'colorBgLayout',
  'colorBgElevated',
  'colorFillSecondary',
  'colorBorder',
  'colorText',
  'colorTextSecondary',
  'colorTextTertiary',
  'colorPrimary',
  'colorSuccess',
  'colorWarning',
  'colorError',
  'colorInfo',
] as const

export default function ThemeBridge() {
  const { token } = antdTheme.useToken()

  useEffect(() => {
    const root = document.documentElement
    for (const name of VAR_NAMES) {
      root.style.setProperty(`--${name}`, String(token[name]))
    }
  }, [token])

  return null
}
