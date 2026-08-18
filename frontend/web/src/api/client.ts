/**
 * API 客户端骨架（RF-04 起点）。
 * 统一请求封装：`{code, message, data}` 解析（接口设计 §2.2）+ 错误处理。
 * 阶段 3 起按页面补全端点方法；类型一律消费 openapi-typescript 生成的 types.ts。
 */

/** 统一响应包装（契约 §2.2） */
export interface ApiEnvelope<T> {
  code: number
  message: string
  data: T
}

const BASE_URL = '/api/v1'

export class ApiError extends Error {
  code: number

  constructor(code: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

/** 从 localStorage `wv_user` 读取登录 token（useAuth 持久化），无则返回 null（游客） */
function readToken(): string | null {
  try {
    const raw = localStorage.getItem('wv_user')
    if (!raw) return null
    return (JSON.parse(raw) as { token?: string }).token ?? null
  } catch {
    return null
  }
}

/** 认证头：登录用户附 `Authorization: Bearer <token>`，游客不附 */
function authHeaders(extra?: HeadersInit): HeadersInit {
  const token = readToken()
  const base: HeadersInit = token ? { Authorization: `Bearer ${token}` } : {}
  return { ...base, ...extra }
}

/** 解析 `{code, message, data}` 信封；非 JSON 响应 / 非 200 业务码抛 ApiError */
async function parseEnvelope<T>(response: Response): Promise<T> {
  let body: ApiEnvelope<T>
  try {
    body = (await response.json()) as ApiEnvelope<T>
  } catch {
    // 非 JSON 响应（5xx / 代理错误）
    throw new ApiError(response.status || 500, response.statusText || '请求失败')
  }
  if (body.code !== 200) {
    throw new ApiError(body.code, body.message)
  }
  return body.data
}

/** 请求封装：统一附 Bearer token，非 200 业务码抛 ApiError */
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...authHeaders(init?.headers) },
  })
  return parseEnvelope<T>(response)
}

/** 文件上传（multipart/form-data）：C-01 /detect/upload、C-02 /detect/batch 复用 */
export async function uploadFile<T>(
  path: string,
  formData: FormData,
  extraHeaders?: HeadersInit,
): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    method: 'POST',
    // 不手动设 Content-Type：浏览器自动生成 multipart boundary
    headers: authHeaders(extraHeaders),
    body: formData,
  })
  return parseEnvelope<T>(response)
}
