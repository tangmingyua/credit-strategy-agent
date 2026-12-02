/**
 * 后端 HTTP 客户端。
 *
 * 前端只与 FastAPI 对话，不读取或配置数据库连接。
 * 开发与预览时 VITE_API_BASE 为空，请求走 Vite 代理到 http://127.0.0.1:8000。
 * 办理过程的 POST SSE 见 sse.ts（浏览器 EventSource 只能 GET）。
 */

import type {
  ApiErrorBody,
  ConfirmBaselineRequest,
  ConfirmBaselineResponse,
  ConfirmSaveRequest,
  ConfirmSaveResponse,
  DatasetInfo,
  HealthResponse,
  SessionSnapshot,
  StrategyRecord,
} from './types'

export class ApiError extends Error {
  readonly status: number
  readonly errorCode?: string
  readonly details?: Record<string, unknown>

  constructor(message: string, status: number, errorCode?: string, details?: Record<string, unknown>) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.errorCode = errorCode
    this.details = details
  }
}

/** 去掉末尾斜杠。空字符串表示同源（经开发代理）。 */
export function apiBase(): string {
  const raw = import.meta.env.VITE_API_BASE
  if (raw === undefined || raw === null) return ''
  return String(raw).trim().replace(/\/+$/, '')
}

export function apiUrl(path: string): string {
  const base = apiBase()
  const normalized = path.startsWith('/') ? path : `/${path}`
  return `${base}${normalized}`
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

function asError(status: number, body: unknown, fallback: string): ApiError {
  if (body && typeof body === 'object') {
    const payload = body as ApiErrorBody
    const message = payload.message || fallback
    return new ApiError(message, status, payload.error_code, payload.details)
  }
  if (typeof body === 'string' && body.trim()) {
    return new ApiError(body, status)
  }
  return new ApiError(fallback, status)
}

export async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let response: Response
  try {
    response = await fetch(apiUrl(path), { ...init, headers })
  } catch {
    throw new ApiError('无法连接后端 API。请确认本地 uvicorn 已在 127.0.0.1:8000 启动。', 0)
  }
  const body = await readBody(response)
  if (!response.ok) {
    throw asError(response.status, body, `请求失败（HTTP ${response.status}）。`)
  }
  return body as T
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/health', { signal })
}

export function getReady(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/ready', { signal })
}

export function listDatasets(signal?: AbortSignal): Promise<DatasetInfo[]> {
  // 外部接口：回测母集元数据，不含贷款明细行。
  return requestJson<DatasetInfo[]>('/tools/datasets', { signal })
}

export function listStrategies(signal?: AbortSignal): Promise<StrategyRecord[]> {
  return requestJson<StrategyRecord[]>('/strategies', { signal })
}

export function getStrategy(strategyId: string, signal?: AbortSignal): Promise<StrategyRecord> {
  return requestJson<StrategyRecord>(`/strategies/${encodeURIComponent(strategyId)}`, { signal })
}

export function getSession(sessionId: string, signal?: AbortSignal): Promise<SessionSnapshot> {
  return requestJson<SessionSnapshot>(`/harness/sessions/${encodeURIComponent(sessionId)}`, { signal })
}

export function confirmSave(
  sessionId: string,
  body: ConfirmSaveRequest,
  signal?: AbortSignal,
): Promise<ConfirmSaveResponse> {
  // 分析师确认接口，不是模型工具；未点击确认不会写入策略库。
  return requestJson<ConfirmSaveResponse>(`/harness/sessions/${encodeURIComponent(sessionId)}/confirm-save`, {
    method: 'POST',
    body: JSON.stringify(body),
    signal,
  })
}

export function confirmBaseline(
  sessionId: string,
  body: ConfirmBaselineRequest,
  signal?: AbortSignal,
): Promise<ConfirmBaselineResponse> {
  // 分析师确认接口，不是模型工具；未点击确认不会切换基准。
  return requestJson<ConfirmBaselineResponse>(
    `/harness/sessions/${encodeURIComponent(sessionId)}/confirm-baseline`,
    {
      method: 'POST',
      body: JSON.stringify(body),
      signal,
    },
  )
}
