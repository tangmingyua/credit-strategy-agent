<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

import type { ComparisonView, HarnessEvent } from '../api/types'
import { session } from '../stores/session'
import { comparisonFromEvent } from '../utils/comparison'
import ClarificationCard from './ClarificationCard.vue'
import ComparisonTable from './ComparisonTable.vue'
import ConfirmSaveCard from './ConfirmSaveCard.vue'
import ProcessTrace from './ProcessTrace.vue'

type TranscriptItem =
  | { kind: 'user'; event: HarnessEvent; key: string }
  | { kind: 'process'; events: HarnessEvent[]; key: string; pending: boolean }
  | { kind: 'clarify'; event: HarnessEvent; key: string }
  | { kind: 'comparison'; view: ComparisonView; key: string }
  | { kind: 'assistant'; event: HarnessEvent; key: string }
  | { kind: 'confirm'; event: HarnessEvent; key: string }
  | { kind: 'notice'; event: HarnessEvent; key: string }

const PROCESS_TYPES = new Set([
  'session_started',
  'model_call_started',
  'model_call_finished',
  'tool_started',
  'tool_finished',
])

const NOTICE_TYPES = new Set([
  'version_saved',
  'baseline_switched',
  'session_completed',
  'session_failed',
  'round_cap_reached',
])

const transcript = ref<HTMLElement | null>(null)

const lastClarificationId = computed(() => {
  const events = session.events.filter((event) => event.type === 'clarification_needed')
  return events[events.length - 1]?.id ?? events[events.length - 1]?.ts ?? ''
})

const items = computed<TranscriptItem[]>(() => {
  const result: TranscriptItem[] = []
  let process: HarnessEvent[] = []

  const flushProcess = (pending = false) => {
    if (!process.length) return
    result.push({
      kind: 'process',
      events: [...process],
      key: process[0].id || `process-${result.length}`,
      pending,
    })
    process = []
  }

  for (const event of session.events) {
    if (PROCESS_TYPES.has(event.type)) {
      process.push(event)
      if (event.type === 'tool_finished' && event.tool === 'propose_candidates') {
        const view = comparisonFromEvent(event)
        flushProcess()
        if (view) result.push({ kind: 'comparison', view, key: event.id || `propose-${result.length}` })
      }
      continue
    }
    flushProcess()
    if (event.type === 'user_message') {
      result.push({ kind: 'user', event, key: event.id || `user-${result.length}` })
    } else if (event.type === 'clarification_needed') {
      result.push({ kind: 'clarify', event, key: event.id || `clarify-${result.length}` })
    } else if (event.type === 'comparison_ready') {
      const view = comparisonFromEvent(event)
      if (view) result.push({ kind: 'comparison', view, key: event.id || `compare-${result.length}` })
    } else if (event.type === 'assistant_message') {
      result.push({ kind: 'assistant', event, key: event.id || `assistant-${result.length}` })
    } else if (event.type === 'waiting_for_confirm') {
      result.push({ kind: 'confirm', event, key: event.id || `confirm-${result.length}` })
    } else if (NOTICE_TYPES.has(event.type)) {
      result.push({ kind: 'notice', event, key: event.id || `notice-${result.length}` })
    }
  }
  if (process.length) {
    flushProcess(session.sending)
  }
  return result
})

const lastConfirmKey = computed(() => {
  const confirms = items.value.filter((item) => item.kind === 'confirm')
  return confirms[confirms.length - 1]?.key ?? ''
})

watch(
  () => session.events.length,
  async () => {
    await nextTick()
    const el = transcript.value
    if (el) el.scrollTop = el.scrollHeight
  },
)

function assistantParagraphs(content: string | undefined): string[] {
  const text = (content || '').trim()
  if (!text) return ['（模型未返回文字结论）']
  return text.split(/\n{2,}/)
}

function noticeClass(type: string): string {
  if (type === 'session_failed') return 'is-error'
  if (type === 'version_saved' || type === 'baseline_switched' || type === 'session_completed') return 'is-ok'
  return ''
}

function eventKey(event: HarnessEvent): string {
  return event.id ?? event.ts ?? ''
}
</script>

<template>
  <div ref="transcript" class="transcript">
    <div class="thread">
      <div v-if="!session.events.length" class="msg msg-assistant">
        <div class="who">信贷策略 Agent</div>
        <div class="body">
          <div class="card start-card">
            <p class="lead">这是策略沙盘与回测复盘工作台。提出目标后，办理循环会调用回测工具；口径不清时会停下来问你，而不会自行选择百分点或相对变化。</p>
            <p class="card-desc">通过率、坏账率等数字只会在工具返回后出现。保存新版本或切换基准都需要你明确点击确认。监控归因等能力尚未接入本屏。</p>
          </div>
        </div>
      </div>

      <div v-for="item in items" :key="item.key" class="msg" :class="item.kind === 'user' ? 'msg-user' : 'msg-assistant'">
        <div v-if="item.kind === 'user'" class="bubble">{{ item.event.content || item.event.message }}</div>
        <template v-else>
          <div v-if="item.kind === 'assistant' || item.kind === 'clarify' || item.kind === 'confirm' || item.kind === 'comparison'" class="who">信贷策略 Agent</div>
          <div class="body">
            <ProcessTrace v-if="item.kind === 'process'" :events="item.events" :pending="item.pending" />
            <ClarificationCard
              v-else-if="item.kind === 'clarify'"
              :event="item.event"
              :active="item.event.type === 'clarification_needed' && eventKey(item.event) === lastClarificationId && session.status === 'waiting_clarification'"
            />
            <ComparisonTable v-else-if="item.kind === 'comparison'" :view="item.view" :selectable="session.pendingCandidates.length > 0" />
            <template v-else-if="item.kind === 'assistant'">
              <p v-for="(paragraph, index) in assistantParagraphs(item.event.content)" :key="index">{{ paragraph }}</p>
            </template>
            <ConfirmSaveCard v-else-if="item.kind === 'confirm'" :active="item.key === lastConfirmKey && session.pendingCandidates.length > 0" />
            <div v-else-if="item.kind === 'notice'" class="notice" :class="noticeClass(item.event.type)">
              {{ item.event.message }}
            </div>
          </div>
        </template>
      </div>

      <p v-if="session.error && !session.events.some((event) => event.type === 'session_failed' && event.message === session.error)" class="notice is-error">
        {{ session.error }}
      </p>
    </div>
  </div>
</template>
