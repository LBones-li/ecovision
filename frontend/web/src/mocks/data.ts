/**
 * MSW Mock 数据（RF-M0）
 * 结构对齐 contracts/openapi.yaml 契约（{code, message, data} + 各端点 data 字段）。
 * 字段名与 openapi-typescript 生成的 types.ts 保持一致。
 */

// ============ A 认证 / B 用户 ============
export const mockUser = {
  id: 1,
  username: 'demo',
  role: 'user',
  nickname: '演示用户',
  letter: '演',
  email: 'demo@example.com',
  phone: null,
  two_factor_enabled: false,
  avatar_path: null,
  created_at: '2026-08-01T04:30:00+00:00',
  last_login_at: '2026-08-10T03:40:00+00:00',
}

export const mockMe = {
  authenticated: true,
  user: mockUser,
}

export const mockLogin = {
  token: 'mock-jwt-token-2026',
  user: mockUser,
}

export const mockRegister = {
  user: { id: 2, username: 'newuser', role: 'user', created_at: '2026-08-10T04:00:00+00:00' },
}

export const mockProfile = {
  user: mockUser,
  metrics: {
    total_records: 128,
    upload_batches: 24,
    report_exports: 8,
    active_days: 36,
  },
}

export const mockDevices = {
  devices: [
    {
      device_token: 'dev-edge-001',
      device_name: '本机 Edge · Windows 11',
      device_os: 'Windows 11',
      last_active: '今天 09:12',
      ip_location: '浙江 杭州',
      is_current: true,
      is_revoked: false,
    },
    {
      device_token: 'dev-iphone-001',
      device_name: 'iPhone 15',
      device_os: 'iOS 18',
      last_active: '昨天 21:04',
      ip_location: '浙江 杭州',
      is_current: false,
      is_revoked: false,
    },
  ],
}

export const mockLoginHistory = {
  total: 5,
  page: 1,
  size: 5,
  items: [
    {
      id: 1,
      login_at: '2026-08-10T03:40:00+00:00',
      status: 'success',
      device_name: '本机 Edge · Windows 11',
      device_os: 'Windows 11',
      ip_address: '127.0.0.1',
      ip_location: '浙江 杭州',
      is_current: true,
    },
    {
      id: 2,
      login_at: '2026-08-09T21:04:00+00:00',
      status: 'success',
      device_name: 'iPhone 15',
      device_os: 'iOS 18',
      ip_address: '192.168.1.5',
      ip_location: '浙江 杭州',
      is_current: false,
    },
  ],
}

// ============ C 识别 ============
const mockDetection = {
  class_id: 0,
  class_name: 'kitchen waste',
  confidence: 0.92,
  box: [120, 80, 360, 420],
  area: 91200,
}

export const mockDetect = {
  detections: [mockDetection],
  counts: { 'kitchen waste': 1 },
  inference_time_ms: 11.2,
  device: 'cuda:0',
  model_version: 'yolov8n-waste-baseline',
  created_at: '2026-08-10T03:45:20+00:00',
  annotated_image_base64:
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  record_id: 105,
  session_id: null,
  status: 'normal',
  confidence: 0.92,
}

export const mockDetectBatch = {
  session_id: 6,
  session_code: 'S20260810_U0344_6',
  total_ms: 486.5,
  summary: {
    total_files: 3,
    total_targets: 5,
    avg_confidence: 0.86,
    failed_count: 0,
  },
  results: [
    { ...mockDetect, record_id: 106 },
    { ...mockDetect, class_name: 'recyclable waste', confidence: 0.81, record_id: 107 },
    {
      ...mockDetect,
      class_name: 'hazardous waste',
      confidence: 0.95,
      status: 'alert',
      record_id: 108,
    },
  ],
}

export const mockSessionStart = {
  session_id: 9,
  session_code: 'S20260810_R0345_9',
  started_at: '2026-08-10T03:45:20+00:00',
  expires_at: '2026-08-10T03:46:20+00:00',
}

export const mockSessionStop = {
  session_id: 9,
  status: 'completed',
  actual_count: 58,
  target_count: 58,
  duration_seconds: 59,
}

// ============ D 记录 / E 会话 ============
const baseRecord = {
  user_id: 1,
  session_id: 7,
  session_code: 'S20260810_0345_7',
  source_type: 'realtime',
  source_name: '实时摄像头',
  backend: 'ultralytics-yolo',
  model_version: 'yolov8n-waste-baseline',
  device: 'cuda:0',
  run_device: 'Edge-Nano-01',
  inference_time_ms: 11.2,
  confidence: 0.92,
  status: 'normal',
  remark: null,
  created_at: '2026-08-10T03:45:20+00:00',
  thumbnail_url: null,
  original_url: null,
  annotated_url: null,
  detections_count: 1,
  top_class: 'kitchen waste',
}

export const mockRecords = {
  total: 128,
  page: 1,
  size: 20,
  items: [
    { ...baseRecord, id: 101 },
    {
      ...baseRecord,
      id: 102,
      source_type: 'upload',
      source_name: 'batch_upload',
      session_id: 6,
      session_code: 'S20260810_U0344_6',
      confidence: 0.95,
      status: 'alert',
      top_class: 'hazardous waste',
    },
    {
      ...baseRecord,
      id: 103,
      source_type: 'realtime',
      confidence: 0.78,
      status: 'low_confidence',
      top_class: 'recyclable waste',
    },
    {
      ...baseRecord,
      id: 104,
      source_type: 'upload',
      source_name: 'batch_upload',
      session_id: 6,
      session_code: 'S20260810_U0344_6',
      confidence: 0.81,
      top_class: 'other waste',
    },
  ],
}

export const mockRecordDetail = {
  record: { ...baseRecord, id: 101 },
  detections: [mockDetection],
}

export const mockRecordsSummary = {
  total: 128,
  source_distribution: { realtime: 84, upload: 44 },
  avg_confidence: 0.87,
  alert_count: 3,
  low_confidence_count: 8,
  top_classes: [
    { class_name: 'recyclable waste', count: 44 },
    { class_name: 'kitchen waste', count: 39 },
    { class_name: 'other waste', count: 32 },
    { class_name: 'hazardous waste', count: 13 },
  ],
  today_count: 42,
}

const mockSessionItem = {
  id: 7,
  session_code: 'S20260810_0345_7',
  source_type: 'realtime',
  status: 'completed',
  run_device: 'Edge-Nano-01',
  started_at: '2026-08-10T03:30:00+00:00',
  ended_at: '2026-08-10T03:31:00+00:00',
  duration_seconds: 60,
  target_count: 58,
  actual_count: 58,
  failed_count: 0,
  avg_confidence: 0.88,
  top_class: 'kitchen waste',
  progress: 100,
}

export const mockSessions = {
  total: 6,
  page: 1,
  size: 20,
  items: [
    mockSessionItem,
    {
      ...mockSessionItem,
      id: 6,
      session_code: 'S20260810_U0344_6',
      source_type: 'upload',
      status: 'completed',
      duration_seconds: 0,
      target_count: 3,
      actual_count: 3,
    },
  ],
}

export const mockSessionDetail = {
  session: mockSessionItem,
  records: mockRecords.items,
}

// ============ F 统计 ============
export const mockStatsSummary = {
  today_record_count: 42,
  average_confidence: 0.87,
  latest_model_version: 'yolov8n-waste-baseline',
  recent_records: mockRecords.items.slice(0, 4),
  class_counts: {
    'recyclable waste': 20,
    'kitchen waste': 10,
    'other waste': 9,
    'hazardous waste': 3,
  },
  daily_counts: [
    { period: '2026-08-04', count: 18 },
    { period: '2026-08-05', count: 26 },
    { period: '2026-08-06', count: 15 },
    { period: '2026-08-07', count: 33 },
    { period: '2026-08-08', count: 22 },
    { period: '2026-08-09', count: 29 },
    { period: '2026-08-10', count: 42 },
  ],
  hourly_counts: Array.from({ length: 24 }, (_, h) => ({ period: `${h}`, count: 1 })),
  today_hourly_classes: [
    { hour: 14, counts: { 'recyclable waste': 4, 'kitchen waste': 2 } },
  ],
}

export const mockStatsOverview = {
  kpi: {
    total_records: 128,
    today_records: 42,
    avg_confidence: 0.87,
    realtime_sessions_today: 5,
    realtime_fps: 15,
    realtime_avg_ms: 11.2,
    upload_batches_today: 3,
    upload_files_today: 12,
    avg_targets_per_batch: 1.8,
  },
  category_distribution: [
    { class_name: 'recyclable waste', count: 44 },
    { class_name: 'kitchen waste', count: 39 },
    { class_name: 'other waste', count: 32 },
    { class_name: 'hazardous waste', count: 13 },
  ],
  source_compare: { realtime: 84, upload: 44 },
  hourly: [
    { hour: '08', count: 3 },
    { hour: '12', count: 5 },
    { hour: '14', count: 8 },
  ],
  heatmap: [
    { day: '周一', hour: '08', count: 1 },
    { day: '周一', hour: '12', count: 2 },
  ],
  category_table: [
    { class_name: 'recyclable waste', count: 44, avg_confidence: 0.89 },
    { class_name: 'kitchen waste', count: 39, avg_confidence: 0.86 },
  ],
}

export const mockStatsTrend = {
  granularity: 'day',
  periods: [
    { period: '08-04', count: 18 },
    { period: '08-05', count: 26 },
    { period: '08-06', count: 15 },
    { period: '08-07', count: 33 },
  ],
}

// ============ J 日志 / L 设置 ============
export const mockLogs = {
  total: 96,
  page: 1,
  size: 20,
  items: [
    {
      id: 1,
      created_at: '2026-08-10T03:45:20+00:00',
      level: 'INFO',
      module: 'recognition',
      type: 'system',
      user_id: null,
      op_type: null,
      action: null,
      ip_address: null,
      message: '识别记录写入：record_id=101',
    },
    {
      id: 2,
      created_at: '2026-08-10T03:30:00+00:00',
      level: 'WARN',
      module: 'training',
      type: 'system',
      user_id: null,
      op_type: null,
      action: null,
      ip_address: null,
      message: '训练任务 T-12 进度 45%',
    },
    {
      id: 3,
      created_at: '2026-08-10T03:20:00+00:00',
      level: 'INFO',
      module: 'account',
      type: 'operation',
      user_id: 1,
      op_type: 'settings',
      action: 'update',
      ip_address: '127.0.0.1',
      message: '更新设置：threshold.value 0.60→0.75',
    },
  ],
}

export const mockLogSummary = {
  total: 96,
  errors_today: 2,
  levels: { ERROR: 2, WARN: 8, INFO: 64, DEBUG: 22 },
}

export const mockSettingsMap = {
  'threshold.unified': {
    key: 'threshold.unified',
    value: 'true',
    value_type: 'bool',
    scope: 'persist',
    category: '识别参数',
    description: '统一设置两来源置信度阈值',
    updated_at: '2026-08-10T02:00:00+00:00',
  },
  'threshold.value': {
    key: 'threshold.value',
    value: '0.60',
    value_type: 'float',
    scope: 'persist',
    category: '识别参数',
    description: '低于该值标记为低置信',
    updated_at: '2026-08-10T02:00:00+00:00',
  },
  'model.resolution': {
    key: 'model.resolution',
    value: '640',
    value_type: 'enum',
    scope: 'session',
    category: '识别参数',
    description: '推理分辨率',
    updated_at: '2026-08-10T02:00:00+00:00',
  },
  'realtime.fps_max': {
    key: 'realtime.fps_max',
    value: '30',
    value_type: 'int',
    scope: 'persist',
    category: '实时识别',
    description: 'FPS 上限',
    updated_at: '2026-08-10T02:00:00+00:00',
  },
  'pref.night_mode': {
    key: 'pref.night_mode',
    value: 'true',
    value_type: 'bool',
    scope: 'persist',
    category: '偏好',
    description: '夜间模式',
    updated_at: '2026-08-10T02:00:00+00:00',
  },
}

export const mockSettings = { settings: mockSettingsMap }

// ============ 阶段 8：评估 / 鲁棒 / 训练 ============
export const mockEvaluateSnapshot = {
  model_version: 'yolov8n-waste-baseline',
  device: 'cuda:0',
  created_at: '2026-08-12T02:00:00+00:00',
  mAP50: 0.8053,
  mAP50_95: 0.6756,
  precision: 0.8329,
  recall: 0.7309,
  class_names: ['recyclable waste', 'other waste', 'kitchen waste', 'hazardous waste'],
  per_class: [
    { class_name: 'kitchen waste', ap50: 0.8377, ap: 0.6900, p: 0.8930, r: 0.7512 },
    { class_name: 'hazardous waste', ap50: 0.8676, ap: 0.7422, p: 0.8470, r: 0.8104 },
  ],
  images: {
    confusion_matrix: '/api/v1/files/eval/confusion_matrix_normalized.png',
    pr_curve: '/api/v1/files/eval/BoxPR_curve.png',
    f1_curve: '/api/v1/files/eval/BoxF1_curve.png',
  },
  confusion_matrix: [],
  pr_curve: [],
  f1_curve: [],
}

export const mockRobustRun = {
  results: [
    { scene: 'light', passed: 9, total: 10, accuracy: 0.9 },
    { scene: 'blur', passed: 8, total: 10, accuracy: 0.8 },
    { scene: 'noise', passed: 9, total: 10, accuracy: 0.9 },
    { scene: 'occlusion', passed: 8, total: 10, accuracy: 0.8 },
    { scene: 'multi', passed: 9, total: 10, accuracy: 0.9 },
  ],
  overall_accuracy: 0.86,
}

export const mockTrainTasks = {
  total: 1,
  page: 1,
  size: 20,
  items: [
    {
      id: 1,
      status: 'completed',
      base_model: 'yolov8n.pt',
      epochs: 30,
      imgsz: 640,
      batch: 16,
      progress: 100,
      current_epoch: 30,
      total_epochs: 30,
      device: 'cuda:0',
      error_message: null,
      result_summary: '{"mAP50":0.81}',
      created_at: '2026-08-12T02:00:00+00:00',
      started_at: '2026-08-12T02:00:01+00:00',
      completed_at: '2026-08-12T02:30:00+00:00',
    },
  ],
}
