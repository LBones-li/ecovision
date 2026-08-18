import { beforeEach, describe, expect, it } from 'vitest'

import { coerceValue } from '@/services/settings'
import { useSettings } from '@/stores/useSettings'

/** 设置值强转：兼容后端反序列化真值（true/15/0.6）与 MSW/契约字符串（'true'/'15'/'0.6'）。 */
describe('coerceValue', () => {
  it('布尔归一（true / "true"）', () => {
    expect(coerceValue(true, false)).toBe(true)
    expect(coerceValue('true', false)).toBe(true)
    expect(coerceValue(false, true)).toBe(false)
    expect(coerceValue('false', true)).toBe(false)
  })

  it('数字归一（15 / "15" / "0.6"）', () => {
    expect(coerceValue(15, 30)).toBe(15)
    expect(coerceValue('15', 30)).toBe(15)
    expect(coerceValue('0.6', 0.5)).toBe(0.6)
  })

  it('无法强转的字符串原样返回', () => {
    expect(coerceValue('yolov8n-waste-baseline', 'x')).toBe('yolov8n-waste-baseline')
  })

  it('undefined / null 回退 fallback', () => {
    expect(coerceValue(undefined, 30)).toBe(30)
    expect(coerceValue(null, false)).toBe(false)
  })
})

/** useSettings store：缓存 + 强转取值 + 本地热更（node 环境，无网络/localStorage）。 */
describe('useSettings', () => {
  beforeEach(() => {
    useSettings.setState({ values: {}, loaded: false })
  })

  it('未加载时 get 回退 fallback', () => {
    expect(useSettings.getState().get<number>('pref.refresh_interval', 30)).toBe(30)
  })

  it('setValue 后 get 返回新值', () => {
    useSettings.getState().setValue('pref.night_mode', false)
    expect(useSettings.getState().get<boolean>('pref.night_mode', true)).toBe(false)
  })

  it('MSW 字符串值也归一为布尔', () => {
    useSettings.getState().setValue('realtime.auto_start', 'true')
    expect(useSettings.getState().get<boolean>('realtime.auto_start', false)).toBe(true)
  })
})
