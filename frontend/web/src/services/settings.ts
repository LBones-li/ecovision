/**
 * 设置服务层（services 层首个文件，CLAUDE.md：禁止组件内直接 fetch，统一走 services）。
 * 封装 GET/PUT /settings（L-01/L-02）+ 设置值强转，供 useSettings store 与各页面消费。
 */

import { request } from '@/api/client'
import type { components } from '@/api/types'

type SettingListData = components['schemas']['SettingList']['data']

/**
 * 强转设置值：兼容后端反序列化真值（true/15/0.6）与 MSW/契约字符串（'true'/'15'/'0.6'）。
 * 无法强转（如 model.version 字符串）则原样返回。
 */
export function coerceValue(value: unknown, fallback: unknown): unknown {
  if (value === undefined || value === null) return fallback
  if (typeof value === 'boolean' || typeof value === 'number') return value
  const str = String(value)
  if (str === 'true') return true
  if (str === 'false') return false
  const num = Number(str)
  return Number.isNaN(num) ? value : num
}

/** 拉取全量设置（GET /settings），展平为 { key: 值 }（L-01） */
export async function fetchSettings(): Promise<Record<string, unknown>> {
  const data = await request<SettingListData>('/settings')
  const flat: Record<string, unknown> = {}
  for (const [key, item] of Object.entries(data.settings ?? {})) flat[key] = item.value
  return flat
}

/** 批量更新设置（PUT /settings）（L-02） */
export async function updateSettings(patch: Record<string, unknown>): Promise<void> {
  await request<unknown>('/settings', { method: 'PUT', body: JSON.stringify({ settings: patch }) })
}
