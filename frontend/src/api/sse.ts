/**
 * 消费办理循环的 POST SSE。
 *
 * 浏览器原生 EventSource 只支持 GET，而开始/继续办理是 POST /harness/sessions[/{id}/messages]。
 * 因此使用 fetch + ReadableStream，按 event/data 块解析。
 * GET /harness/sessions/{id}/events 仅用于回放已产生的事件，不是实时推送进行中的循环。
 */

import { ApiError, apiUrl } from './client'
import type { ApiErrorBody, HarnessEvent } from './types'

export interface StartOrContinueBody {
  message: string
  stream: boolean
  max_rounds?: number
}

function parseSseBlock(block: string): HarnessEvent | null {
  const lines = block.replace(/\r/g, '').split('\n')
  const dataLines: string[] = []
  let eventType: string | undefined
  for (const line of lines) {
    if (!line || line.startsWith(':')) continue
    if (line.startsWith('event:')) {
      eventType = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart())
    }
  }
  if (dataLines.length === 0) return null
  const raw = dataLines.join('\n')
  try {
    const parsed = JSON.parse(raw) as HarnessEvent
    if (eventType && !parsed.type) parsed.type = eventType
    return parsed
  } catch {
    return {
      type: eventType || 'unknown',
      message: raw,
    }
  }
}

function errorFromHttpBody(status: number, text: string): ApiError {
  try {
    const payload = JSON.parse(text) as ApiErrorBody
    return new ApiError(
      payload.message || `请求失败（HTTP ${status}）。`,
      status,
      payload.error_code,
      payload.details,
    )
  } catch {
    return new ApiError(text.trim() || `请求失败（HTTP ${status}）。`, status)
  }
}

export async function postSessionSse(
  path: string,
  body: StartOrContinueBody,
  onEvent: (event: HarnessEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(apiUrl(path), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify(body),
      signal,
    })
  } catch {
    if (signal?.aborted) return
    throw new ApiError('无法连接后端 API。请确认本地 uvicorn 已在 127.0.0.1:8000 启动。', 0)
  }

  const contentType = response.headers.get('content-type') || ''
  if (!response.ok) {
    const text = await response.text()
    throw errorFromHttpBody(response.status, text)
  }
  if (!contentType.includes('text/event-stream')) {
    // 非流式或错误被当成 JSON 返回时，尽量给出可读说明
    const text = await response.text()
    throw new ApiError(text.trim() || '后端未返回事件流。', response.status)
  }
  if (!response.body) {
    throw new ApiError('浏览器未能读取事件流。', response.status)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() ?? ''
    for (const part of parts) {
      const event = parseSseBlock(part)
      if (event && event.type !== 'stream_end') {
        onEvent(event)
      }
    }
  }
  if (buffer.trim()) {
    const event = parseSseBlock(buffer)
    if (event && event.type !== 'stream_end') {
      onEvent(event)
    }
  }
}

export function startSessionSse(
  message: string,
  onEvent: (event: HarnessEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return postSessionSse('/harness/sessions', { message, stream: true }, onEvent, signal)
}

export function continueSessionSse(
  sessionId: string,
  message: string,
  onEvent: (event: HarnessEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return postSessionSse(
    `/harness/sessions/${encodeURIComponent(sessionId)}/messages`,
    { message, stream: true },
    onEvent,
    signal,
  )
}
