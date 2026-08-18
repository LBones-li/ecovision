import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

/** React i18n 字典键一致性（zh/en 必须完全对齐）。 */
const zh = JSON.parse(readFileSync(fileURLToPath(new URL('../src/i18n/zh.json', import.meta.url)), 'utf-8')) as Record<string, string>
const en = JSON.parse(readFileSync(fileURLToPath(new URL('../src/i18n/en.json', import.meta.url)), 'utf-8')) as Record<string, string>

describe('i18n dictionaries', () => {
  it('zh/en 键数量与集合完全一致', () => {
    expect(Object.keys(zh).length).toBe(Object.keys(en).length)
    const onlyZh = Object.keys(zh).filter((k) => !(k in en))
    const onlyEn = Object.keys(en).filter((k) => !(k in zh))
    expect(onlyZh).toEqual([])
    expect(onlyEn).toEqual([])
  })

  it('关键命名空间键存在', () => {
    for (const key of ['history.title', 'overview.kpi.cumTotal', 'settings.secAccount', 'home.rec.start', 'login.title']) {
      expect(typeof zh[key]).toBe('string')
      expect(typeof en[key]).toBe('string')
    }
  })

  it('值非空', () => {
    for (const value of Object.values(zh)) {
      expect(value.trim().length).toBeGreaterThan(0)
    }
  })
})
