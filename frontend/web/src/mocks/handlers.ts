/**
 * MSW Mock Handlers（RF-M0）
 * 按 contracts/openapi.yaml 契约注册 `/api/v1/*` 端点，前端全流程不依赖真实后端可开发。
 * 统一响应包装 {code, message, data}（接口设计 §2.2）；文件流端点返回二进制/CSV。
 */

import { http, HttpResponse, ws } from 'msw'

import {
  mockDetect,
  mockDetectBatch,
  mockDevices,
  mockEvaluateSnapshot,
  mockLogin,
  mockLoginHistory,
  mockLogs,
  mockLogSummary,
  mockMe,
  mockProfile,
  mockRecordDetail,
  mockRecords,
  mockRecordsSummary,
  mockRegister,
  mockRobustRun,
  mockSessionDetail,
  mockSessionStart,
  mockSessionStop,
  mockSessions,
  mockSettings,
  mockStatsOverview,
  mockStatsSummary,
  mockStatsTrend,
  mockTrainTasks,
} from './data'

const ok = (data: unknown) => HttpResponse.json({ code: 200, message: 'success', data })
const okNull = () => ok(null)

export const handlers = [
  // ============ N 系统 ============
  http.get('/api/v1/health', () => ok({ status: 'ok', version: '0.1.0', uptime_seconds: 3600 })),
  http.get('/api/v1/ready', () =>
    ok({
      status: 'ready',
      model_loaded: true,
      model_version: 'yolov8n-waste-baseline',
      device: 'cuda:0',
      database: 'ok',
    }),
  ),

  // ============ A 认证 ============
  http.post('/api/v1/auth/register', async ({ request }) => {
    const body = (await request.json()) as { username: string }
    return ok({ ...mockRegister, user: { ...mockRegister.user, username: body.username } })
  }),
  http.post('/api/v1/auth/login', async ({ request }) => {
    const body = (await request.json()) as { username: string }
    return ok({ ...mockLogin, user: { ...mockLogin.user, username: body.username } })
  }),
  http.post('/api/v1/auth/logout', () => okNull()),
  http.get('/api/v1/auth/me', () => ok(mockMe)),

  // ============ B 用户 ============
  http.get('/api/v1/user/profile', () => ok(mockProfile)),
  http.put('/api/v1/user/profile', async ({ request }) => {
    const body = (await request.json()) as { nickname?: string }
    return ok({ user: { ...mockProfile.user, nickname: body.nickname ?? mockProfile.user.nickname } })
  }),
  http.post('/api/v1/user/password', () => okNull()),
  http.get('/api/v1/user/devices', () => ok(mockDevices)),
  http.post('/api/v1/user/devices/:deviceId/revoke', () => okNull()),
  http.get('/api/v1/user/login-history', () => ok(mockLoginHistory)),

  // ============ C 识别 ============
  http.post('/api/v1/detect/upload', () => ok(mockDetect)),
  http.post('/api/v1/detect/batch', () => ok(mockDetectBatch)),
  http.post('/api/v1/detect/image', () => ok(mockDetect)),
  http.post('/api/v1/detect/session/start', () => ok(mockSessionStart)),
  http.post('/api/v1/detect/session/stop', () => ok(mockSessionStop)),
  // MJPEG 流（占位：返回一个极小 JPEG 帧）
  http.get('/api/v1/detect/realtime/mjpeg', () =>
    HttpResponse.arrayBuffer(new ArrayBuffer(0), {
      headers: { 'Content-Type': 'multipart/x-mixed-replace; boundary=frame' },
    }),
  ),

  // ============ D 记录 ============
  http.get('/api/v1/records', () => ok(mockRecords)),
  http.get('/api/v1/records/summary', () => ok(mockRecordsSummary)),
  http.get('/api/v1/records/:recordId', ({ params }) =>
    ok({ ...mockRecordDetail, record: { ...mockRecordDetail.record, id: Number(params.recordId) } }),
  ),
  http.delete('/api/v1/records/:recordId', () => okNull()),

  // ============ E 会话 ============
  http.get('/api/v1/sessions', () => ok(mockSessions)),
  http.get('/api/v1/sessions/:sessionId', () => ok(mockSessionDetail)),

  // ============ F 统计 ============
  http.get('/api/v1/stats/summary', () => ok(mockStatsSummary)),
  http.get('/api/v1/stats/overview', () => ok(mockStatsOverview)),
  http.get('/api/v1/stats/trend', () => ok(mockStatsTrend)),

  // ============ J 日志 ============
  http.get('/api/v1/logs', () => ok(mockLogs)),
  http.get('/api/v1/logs/summary', () => ok(mockLogSummary)),

  // ============ L 设置 ============
  http.get('/api/v1/settings', () => ok(mockSettings)),
  http.put('/api/v1/settings', async ({ request }) => {
    const body = (await request.json()) as { settings?: Record<string, unknown> }
    return ok({ settings: { ...mockSettings.settings, ...(body.settings ?? {}) } })
  }),
  http.get('/api/v1/settings/log', () => ok(mockLogs)),

  // ============ M 文件 ============
  http.get('/api/v1/files/:recordId/:resource', () =>
    HttpResponse.arrayBuffer(new ArrayBuffer(0), {
      headers: { 'Content-Type': 'image/png' },
    }),
  ),

  // ============ 阶段 8：评估 / 鲁棒 / 训练 ============
  http.get('/api/v1/evaluate/snapshot', () => ok(mockEvaluateSnapshot)),
  http.post('/api/v1/robust/run', () => ok(mockRobustRun)),
  http.get('/api/v1/train/status', () => ok(mockTrainTasks.items[0])),
  http.get('/api/v1/train/tasks', () => ok(mockTrainTasks)),
  http.post('/api/v1/train', () => ok(mockTrainTasks.items[0])),
]

// ============ C-07 WS /detect/realtime ============
// MSW 2.x ws.link API：返回 WebSocketHandler（可传入 setupWorker）
const realtimeSocket = ws
  .link('/api/v1/detect/realtime')
  .addEventListener('connection', ({ client }) => {
    client.addEventListener('message', (event) => {
      const data = event.data
      // 心跳：返回 pong
      if (typeof data === 'string' && data.includes('"type":"ping"')) {
        client.send(JSON.stringify({ type: 'pong' }))
        return
      }
      // 帧（二进制或字符串）：返回推理结果
      client.send(
        JSON.stringify({
          frame_id: 1024,
          detections: [
            {
              class_id: 0,
              class_name: 'kitchen waste',
              confidence: 0.92,
              box: [120, 80, 360, 420],
              area: 91200,
            },
          ],
          counts: { 'kitchen waste': 1 },
          inference_time_ms: 11.2,
          fps: 15.0,
          persisted: true,
          error: null,
        }),
      )
    })
  })

export { realtimeSocket }
