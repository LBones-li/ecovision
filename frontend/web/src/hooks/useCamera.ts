/**
 * 摄像头 hook（PRD F-02 模式 A：getUserMedia → WS 帧上行）。
 * 启动/停止 + Canvas JPEG 压缩捕获（q0.75 起，PRD F-07 自适应压缩）。
 */

import { useCallback, useEffect, useRef, useState } from 'react'

export interface CameraController {
  /** 摄像头是否已启动 */
  active: boolean
  /** 启动失败原因（权限拒绝 / 无设备），null=无错误 */
  error: string | null
  start: () => Promise<MediaStream | null>
  stop: () => void
}

/** 捕获 video 当前帧 → JPEG bytes（Canvas 压缩，q 质量） */
export function captureJpeg(video: HTMLVideoElement, canvas: HTMLCanvasElement, quality = 0.75): Uint8Array | null {
  const ctx = canvas.getContext('2d')
  if (!ctx || !video.videoWidth) return null
  canvas.width = video.videoWidth
  canvas.height = video.videoHeight
  ctx.drawImage(video, 0, 0)
  const base64 = canvas.toDataURL('image/jpeg', quality).split(',')[1]
  if (!base64) return null
  const bin = atob(base64)
  const bytes = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
  return bytes
}

export function useCamera(): CameraController {
  const streamRef = useRef<MediaStream | null>(null)
  const [active, setActive] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const start = useCallback(async () => {
    setError(null)
    try {
      // 640x360：与后端模型输入对齐，减少压缩/传输开销
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 360 } },
        audio: false,
      })
      streamRef.current = stream
      setActive(true)
      return stream
    } catch (e) {
      setError(
        e instanceof DOMException && e.name === 'NotAllowedError'
          ? '摄像头权限被拒绝'
          : e instanceof DOMException && e.name === 'NotFoundError'
            ? '未检测到摄像头设备'
            : '无法访问摄像头',
      )
      return null
    }
  }, [])

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    setActive(false)
  }, [])

  // unmount 释放
  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach((track) => track.stop())
      streamRef.current = null
    }
  }, [])

  return { active, error, start, stop }
}
