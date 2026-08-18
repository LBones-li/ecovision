import { create } from 'zustand'

import { request } from '@/api/client'
import i18n from '@/i18n'

export type UserMode = 'guest' | 'operator'

export interface AuthUser {
  mode: UserMode
  nickname: string
  letter: string
  username?: string
  token?: string
  role?: 'user'
}

const USER_KEY = 'wv_user'

const GUEST_USER: AuthUser = { mode: 'guest', nickname: '游客', letter: '客' }

const loadUser = (): AuthUser | null => {
  try {
    const raw = localStorage.getItem(USER_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<AuthUser>
    return { mode: 'guest', nickname: '游客', letter: '客', ...parsed }
  } catch {
    return null
  }
}

/** 设备指纹（登录设备管理分组键，localStorage 持久 UUID） */
const deviceToken = (() => {
  const KEY = 'wv_device_token'
  try {
    const existing = localStorage.getItem(KEY)
    if (existing) return existing
    const token = `dev-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
    localStorage.setItem(KEY, token)
    return token
  } catch {
    return `dev-${Date.now().toString(36)}`
  }
})()

interface AuthState {
  user: AuthUser | null
  isGuest: boolean
  /** 以游客身份进入（游客不落库，仅本地会话态） */
  enterAsGuest: () => void
  logout: () => void
  /** 阶段 3 接入真实登录后调用 */
  setUser: (user: AuthUser) => void
  /** 登录：POST /auth/login，成功写入 user + token */
  login: (username: string, password: string) => Promise<void>
  /** 注册：POST /auth/register（成功不自动登录，跳登录 Tab 由页面处理） */
  register: (username: string, password: string) => Promise<void>
}

/** 登录态（阶段 3：接入 /auth/login、/auth/register + 设备信息采集） */
export const useAuth = create<AuthState>((set) => {
  const user = loadUser()
  return {
    user,
    isGuest: user == null || user.mode === 'guest',
    enterAsGuest: () => {
      try {
        localStorage.setItem(USER_KEY, JSON.stringify(GUEST_USER))
      } catch {
        /* ignore */
      }
      set({ user: GUEST_USER, isGuest: true })
    },
    logout: () => {
      try {
        localStorage.removeItem(USER_KEY)
      } catch {
        /* ignore */
      }
      set({ user: null, isGuest: true })
    },
    setUser: (user) => {
      try {
        localStorage.setItem(USER_KEY, JSON.stringify(user))
      } catch {
        /* ignore */
      }
      set({ user, isGuest: user.mode === 'guest' })
    },
    login: async (username, password) => {
      // 设备名按当前语言生成（zh/en 双语，登录设备/登录历史展示）
      const deviceName = i18n.t('common.deviceLocal')
      const data = await request<{ token: string; user: AuthUser }>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password, device_token: deviceToken, device_name: deviceName }),
      })
      const logged: AuthUser = {
        mode: 'operator',
        username: data.user.username ?? username,
        nickname: data.user.nickname ?? username,
        letter: (data.user.nickname ?? username).slice(0, 1),
        role: 'user',
        token: data.token,
      }
      try {
        localStorage.setItem(USER_KEY, JSON.stringify(logged))
      } catch {
        /* ignore */
      }
      set({ user: logged, isGuest: false })
    },
    register: async (username, password) => {
      await request<unknown>('/auth/register', {
        method: 'POST',
        body: JSON.stringify({ username, password, confirm_password: password }),
      })
      // 注册成功不自动登录（需求：跳登录页由用户登录）
    },
  }
})
