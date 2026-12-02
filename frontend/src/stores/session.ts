import { computed, reactive } from 'vue'

import { ApiError, confirmBaseline, confirmSave, getSession } from '../api/client'
import { continueSessionSse, startSessionSse } from '../api/sse'
import type {
  ComparisonView,
  ConfirmBaselineRequest,
  ConfirmSaveRequest,
  ConfirmSaveResponse,
  HarnessEvent,
  PendingCandidate,
  SessionStatus,
} from '../api/types'
import { comparisonFromEvent } from '../utils/comparison'
import { refreshStrategies } from './library'

export const session = reactive({
  sessionId: null as string | null,
  status: 'idle' as SessionStatus | string,
  events: [] as HarnessEvent[],
  pendingCandidates: [] as PendingCandidate[],
  comparison: null as ComparisonView | null,
  selectedCandidateId: '' as string,
  assistantText: '' as string,
  busy: false,
  sending: false,
  error: '' as string,
  confirmBusy: false,
  lastSaved: null as ConfirmSaveResponse | null,
})

let abortController: AbortController | null = null
const seenEventIds = new Set<string>()

export const canSend = computed(() => !session.sending)
export const needsClarification = computed(() => session.status === 'waiting_clarification')
export const needsConfirm = computed(() => session.status === 'waiting_confirm' || session.pendingCandidates.length > 0)

function resetSeen(): void {
  seenEventIds.clear()
}

export function resetSession(): void {
  abortController?.abort()
  abortController = null
  session.sessionId = null
  session.status = 'idle'
  session.events = []
  session.pendingCandidates = []
  session.comparison = null
  session.selectedCandidateId = ''
  session.assistantText = ''
  session.busy = false
  session.sending = false
  session.error = ''
  session.confirmBusy = false
  session.lastSaved = null
  resetSeen()
}

function eventKey(event: HarnessEvent): string | null {
  return event.id ? event.id : null
}

function applyEvent(event: HarnessEvent): void {
  const key = eventKey(event)
  if (key) {
    if (seenEventIds.has(key)) return
    seenEventIds.add(key)
  } else if (session.events.length) {
    const last = session.events[session.events.length - 1]
    if (last.type === event.type && last.message === event.message && last.ts === event.ts) return
  }

  session.events.push(event)
  if (event.session_id) session.sessionId = event.session_id

  switch (event.type) {
    case 'session_started':
      if (session.status === 'idle' || session.status === 'created') session.status = 'running'
      break
    case 'clarification_needed':
      session.status = 'waiting_clarification'
      session.error = ''
      break
    case 'waiting_for_confirm':
      session.status = 'waiting_confirm'
      break
    case 'session_completed':
      session.status = 'completed'
      break
    case 'session_failed':
      session.status = 'failed'
      session.error = event.message
      break
    case 'round_cap_reached':
      session.status = 'round_capped'
      break
    case 'assistant_message':
      if (typeof event.content === 'string') session.assistantText = event.content
      break
    default:
      break
  }

  const comparison = comparisonFromEvent(event)
  if (comparison) session.comparison = comparison
}

async function refreshSnapshot(sessionId: string): Promise<void> {
  try {
    const snapshot = await getSession(sessionId)
    session.sessionId = snapshot.session_id
    session.status = snapshot.status
    session.assistantText = snapshot.assistant_text ?? session.assistantText
    session.pendingCandidates = snapshot.pending_candidates ?? []
    if (!session.selectedCandidateId && session.pendingCandidates[0]) {
      session.selectedCandidateId = session.pendingCandidates[0].id
    }
    if (session.pendingCandidates.every((item) => item.id !== session.selectedCandidateId)) {
      session.selectedCandidateId = session.pendingCandidates[0]?.id ?? ''
    }
    for (const event of snapshot.events) applyEvent(event)
  } catch (err) {
    if (err instanceof ApiError && err.errorCode === 'SESSION_NOT_FOUND') {
      session.error = '找不到该次办理。会话保存在 API 进程内存中，重启后端后会丢失。'
      session.status = 'failed'
    }
  }
}

export async function sendMessage(text: string): Promise<void> {
  const message = text.trim()
  if (!message || session.sending) return

  abortController?.abort()
  abortController = new AbortController()
  session.sending = true
  session.busy = true
  session.error = ''
  session.status = 'running'

  const onEvent = (event: HarnessEvent) => applyEvent(event)

  try {
    if (session.sessionId) {
      await continueSessionSse(session.sessionId, message, onEvent, abortController.signal)
    } else {
      await startSessionSse(message, onEvent, abortController.signal)
    }
    if (session.sessionId) {
      await refreshSnapshot(session.sessionId)
    }
  } catch (err) {
    if (abortController?.signal.aborted) return
    session.error = err instanceof ApiError ? err.message : '办理请求失败。'
    if (!session.events.some((event) => event.type === 'session_failed')) {
      session.status = session.sessionId ? session.status : 'failed'
    }
    if (session.sessionId) {
      await refreshSnapshot(session.sessionId)
    }
  } finally {
    session.sending = false
    session.busy = false
  }
}

export async function saveCandidate(payload: ConfirmSaveRequest): Promise<ConfirmSaveResponse> {
  if (!session.sessionId) {
    throw new ApiError('当前没有进行中的办理，无法确认保存。', 0)
  }
  session.confirmBusy = true
  session.error = ''
  try {
    const result = await confirmSave(session.sessionId, payload)
    session.lastSaved = result
    await refreshSnapshot(session.sessionId)
    await refreshStrategies()
    return result
  } catch (err) {
    session.error = err instanceof ApiError ? err.message : '确认保存失败。'
    throw err
  } finally {
    session.confirmBusy = false
  }
}

export async function switchBaseline(payload: ConfirmBaselineRequest): Promise<void> {
  if (!session.sessionId) {
    throw new ApiError('切换基准需要一次仍保留在 API 进程内存中的办理。请先开始一次办理。', 0)
  }
  session.confirmBusy = true
  session.error = ''
  try {
    await confirmBaseline(session.sessionId, payload)
    await refreshSnapshot(session.sessionId)
    await refreshStrategies()
  } catch (err) {
    session.error = err instanceof ApiError ? err.message : '确认切换基准失败。'
    throw err
  } finally {
    session.confirmBusy = false
  }
}
