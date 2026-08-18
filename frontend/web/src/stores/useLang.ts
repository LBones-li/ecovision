import { create } from 'zustand'

import i18n from '@/i18n'

export type Lang = 'zh' | 'en'

interface LangState {
  lang: Lang
  setLang: (lang: Lang) => void
}

/** 语言状态（顶层下拉切换 → i18next → localStorage 持久化） */
export const useLang = create<LangState>((set) => ({
  lang: (i18n.language as Lang) ?? 'zh',
  setLang: (lang) => {
    void i18n.changeLanguage(lang)
    set({ lang })
  },
}))
