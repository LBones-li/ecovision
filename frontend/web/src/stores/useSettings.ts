import { create } from 'zustand'

import { coerceValue, fetchSettings } from '@/services/settings'
import { useAuth } from '@/stores/useAuth'

interface SettingsState {
  /** 扁平缓存 { key: 已反序列化值 }（登录态从 GET /settings 拉取） */
  values: Record<string, unknown>
  /** 是否已加载（失败也置 true，避免请求风暴） */
  loaded: boolean
  /** 登录态拉取全量设置；游客 / 已加载短路 */
  load: () => Promise<void>
  /** 本地热更单键（PUT 成功后同步，避免下次 GET 前读旧值） */
  setValue: (key: string, value: unknown) => void
  /** 强转取值；未加载 / 游客回退 fallback */
  get: <T>(key: string, fallback: T) => T
}

/** 全局设置缓存（CLAUDE.md 规划 useSettings）。游客态短路（GET /settings 需登录），get 回退默认值。 */
export const useSettings = create<SettingsState>((set, get) => ({
  values: {},
  loaded: false,
  load: async () => {
    if (useAuth.getState().isGuest || get().loaded) return
    try {
      set({ values: await fetchSettings(), loaded: true })
    } catch {
      set({ loaded: true })
    }
  },
  setValue: (key, value) => set((s) => ({ values: { ...s.values, [key]: value } })),
  get: (key, fallback) => coerceValue(get().values[key], fallback) as never,
}))
