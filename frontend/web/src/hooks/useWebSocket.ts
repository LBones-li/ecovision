/**
 * 实时识别 WebSocket hook（接口设计 C-07）。
 * 生命周期：连接 / 10s 心跳 / 指数退避重连 / 主动停止。
 * 下行按 `RealtimeDownstream` 分发（含后端 degraded/error 类型）。
 */

import { useCallback, useEffect, useRef } from 'react'

import type { RealtimeDownstream } from '@/api/ws'

export type RealtimeState = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'

export interface RealtimeStatus {
  state: RealtimeState
  code?: number
}

interface RealtimeOptions {
  url: string
  /** true 时连接，false 不连接（由 Home 控制启停） */
  enabled: boolean
  onMessage: (msg: RealtimeDownstream) => void
  onStatus: (status: RealtimeStatus) => void
  /** 指数退避重连上限 */
  maxRetryMs?: number
}

/** 心跳间隔（契约：10s ping） */
const HEARTBEAT_MS = 10000

export function useRealtime({ url, enabled, onMessage, onStatus, maxRetryMs = 10000 }: RealtimeOptions) {
  const wsRef = useRef<WebSocket | null>(null)
  const retryRef = useRef(0)
  const timerRef = useRef<number | null>(null)
  const heartbeatRef = useRef<number | null>(null)
  const closedByUser = useRef(false)
  const onMessageRef = useRef(onMessage)
  const onStatusRef = useRef(onStatus)
  onMessageRef.current = onMessage
  onStatusRef.current = onStatus

  const clearTimers = useCallback(() => {
    if (heartbeatRef.current) window.clearInterval(heartbeatRef.current)
    if (timerRef.current) window.clearTimeout(timerRef.current)
    heartbeatRef.current = null
    timerRef.current = null
  }, [])

  const connect = useCallback(() => {
    clearTimers()
    const ws = new WebSocket(url)
    wsRef.current = ws
    onStatusRef.current({ state: retryRef.current > 0 ? 'reconnecting' : 'connecting' })

    ws.onopen = () => {
      retryRef.current = 0
      onStatusRef.current({ state: 'open' })
      heartbeatRef.current = window.setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send('{"type":"ping"}')
      }, HEARTBEAT_MS)
    }

    ws.onmessage = (event) => {
      try {
        onMessageRef.current(JSON.parse(event.data as string) as RealtimeDownstream)
      } catch {
        /* 非 JSON 消息忽略 */
      }
    }

    ws.onclose = (event) => {
      clearTimers()
      if (closedByUser.current) {
        onStatusRef.current({ state: 'closed', code: event.code })
        return
      }
      // 指数退避重连：1s→2s→4s…封顶 maxRetryMs
      const delay = Math.min(1000 * 2 ** retryRef.current, maxRetryMs)
      retryRef.current += 1
      onStatusRef.current({ state: 'reconnecting' })
      timerRef.current = window.setTimeout(() => connect(), delay)
    }

    ws.onerror = () => {
      /* 错误由 onclose 统一处理（重连） */
    }
  }, [url, maxRetryMs, clearTimers])

  useEffect(() => {
    if (!enabled) return
    closedByUser.current = false
    connect()
    return () => {
      closedByUser.current = true
      clearTimers()
      wsRef.current?.close()
      wsRef.current = null
    }
  }, [enabled, connect, clearTimers])

  /** 主动停止（用户点击停止 / 会话结束） */
  const stop = useCallback(() => {
    closedByUser.current = true
    clearTimers()
    wsRef.current?.close()
    wsRef.current = null
  }, [clearTimers])

  /** 发送帧（仅 open 态） */
  const send = useCallback((data: string | ArrayBufferLike | ArrayBufferView | Blob) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(data)
  }, [])

  return { send, stop }
}
