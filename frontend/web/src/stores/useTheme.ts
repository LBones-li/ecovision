import { create } from 'zustand'

export type ThemeMode = 'dark' | 'light'

const THEME_KEY = 'waste_theme'

const savedTheme = ((): ThemeMode => {
  try {
    return localStorage.getItem(THEME_KEY) === 'light' ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
})()

interface ThemeState {
  theme: ThemeMode
  toggle: () => void
  setTheme: (theme: ThemeMode) => void
}

/** 主题状态（默认深色，全站生效并刷新保持，对齐首页 PRD F-04/BR-08） */
export const useTheme = create<ThemeState>((set, get) => ({
  theme: savedTheme,
  toggle: () => {
    const next = get().theme === 'dark' ? 'light' : 'dark'
    get().setTheme(next)
  },
  setTheme: (theme) => {
    try {
      localStorage.setItem(THEME_KEY, theme)
    } catch {
      /* ignore */
    }
    set({ theme })
  },
}))
