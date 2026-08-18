/**
 * 实时识别 WebSocket 客户端（接口设计 C-07 /detect/realtime）。
 *
 * - 握手 query：`session_id`（必填）、`token`（游客可省）
 * - 帧上行：二进制 `4B 大端 frame_id + JPEG`
 * - 心跳：10s 发 `{"type":"ping"}` → 服务端 `{"type":"pong"}`
 * - 下行 JSON：RealtimeDownstreamMessage；后端额外 `degraded`/`error` 类型不在 TS 中
 */

import type { components } from '@/api/types'

/** 下行消息（放宽 type：后端 degraded/error 消息不在 RealtimeDownstreamMessage 枚举内） */
export type RealtimeDownstream = components['schemas']['RealtimeDownstreamMessage'] & {
  type?: string
}

/** 服务端 close code → 提示文案（契约 C-07 / realtime.py） */
export const REALTIME_CLOSE_TEXT: Record<number, string> = {
  4400: '会话已到时长上限',
  4401: '登录已失效',
  4403: '无权操作他人会话',
  4404: '会话不存在或已结束',
  4429: '推理负载过高',
}

export function realtimeUrl(sessionId: number, token?: string | null): string {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const params = new URLSearchParams({ session_id: String(sessionId) })
  if (token) params.set('token', token)
  return `${proto}://${window.location.host}/api/v1/detect/realtime?${params.toString()}`
}

/** 帧上行：4B 大端 frame_id + JPEG */
export function frameMessage(frameId: number, jpeg: Uint8Array): Uint8Array {
  const header = new Uint8Array(4)
  new DataView(header.buffer).setUint32(0, frameId, false)
  const payload = new Uint8Array(4 + jpeg.length)
  payload.set(header, 0)
  payload.set(jpeg, 4)
  return payload
}
