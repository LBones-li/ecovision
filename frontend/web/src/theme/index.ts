import type { ThemeConfig } from 'antd'
import { theme as antdTheme } from 'antd'

/**
 * 主题唯一配置点（CLAUDE.md：颜色值以 原型图/_shell.css 实测为准，原型为还原权威）。
 * _shell.css 深色实测：bg #0B0B0D / card #17171B / block #1E1E23 / line rgba(255,255,255,.06)
 * 主色 #E8542F / 绿 #3DDC84 / 黄 #F5B841 / 红 #FF4D4F / 蓝 #4C8DFF
 * 侧边导航选中态：品牌橙底 + 白字（高对比）
 */
const darkPalette = {
  colorPrimary: '#E8542F',
  colorSuccess: '#3DDC84',
  colorWarning: '#F5B841',
  colorError: '#FF4D4F',
  colorInfo: '#4C8DFF',
  colorBgLayout: '#0B0B0D',
  colorBgContainer: '#17171B',
  colorFillSecondary: '#1E1E23',
  colorBorder: 'rgba(255,255,255,.06)',
  colorText: '#F5F5F7',
  colorTextSecondary: '#B8B8C0',
  colorTextTertiary: '#8A8A93',
}

const lightPalette = {
  colorPrimary: '#E8542F',
  colorSuccess: '#3DDC84',
  colorWarning: '#F5B841',
  colorError: '#FF4D4F',
  colorInfo: '#4C8DFF',
  colorBgLayout: '#F4F5F7',
  colorBgContainer: '#FFFFFF',
  colorFillSecondary: '#ECEFF3',
  colorBorder: 'rgba(20,24,32,.08)',
  colorText: '#1A1D24',
  colorTextSecondary: '#4A4F5A',
  colorTextTertiary: '#8A8F9A',
}

function buildConfig(palette: Record<string, string>, dark: boolean): ThemeConfig {
  return {
    algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
    token: {
      colorPrimary: palette.colorPrimary,
      colorSuccess: palette.colorSuccess,
      colorWarning: palette.colorWarning,
      colorError: palette.colorError,
      colorInfo: palette.colorInfo,
      colorBgLayout: palette.colorBgLayout,
      colorBgContainer: palette.colorBgContainer,
      colorFillSecondary: palette.colorFillSecondary,
      colorBorder: palette.colorBorder,
      colorText: palette.colorText,
      colorTextSecondary: palette.colorTextSecondary,
      colorTextTertiary: palette.colorTextTertiary,
      borderRadius: 10,
      fontSize: 13,
    },
    components: {
      Layout: {
        siderBg: palette.colorBgContainer,
        headerBg: palette.colorBgLayout,
        headerHeight: 64,
      },
      Menu: {
        // 侧边导航：圆角整项高亮（品牌橙底 + 白字），补充 hover 可见态
        itemHeight: 48,
        itemBorderRadius: 8,
        itemMarginInline: 8,
        itemSelectedBg: palette.colorPrimary,
        itemSelectedColor: '#FFFFFF',
        itemHoverBg: 'rgba(232, 84, 47, 0.12)',
        itemHoverColor: palette.colorPrimary,
        darkItemBg: 'transparent',
        darkItemColor: '#B8B8C0',
        darkItemHoverBg: 'rgba(232, 84, 47, 0.16)',
        darkItemHoverColor: '#F5F5F7',
        darkItemSelectedBg: palette.colorPrimary,
        darkItemSelectedColor: '#FFFFFF',
      },
    },
  }
}

export const antdDarkConfig = buildConfig(darkPalette, true)
export const antdLightConfig = buildConfig(lightPalette, false)
