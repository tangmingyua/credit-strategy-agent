<script setup lang="ts">
import { nextTick, ref } from 'vue'

import { connection } from '../stores/connection'
import { sendMessage, session } from '../stores/session'

const text = ref('')
const area = ref<HTMLTextAreaElement | null>(null)

const chips = ['把通过率收紧 5%', '列出当前已保存的策略和基准版本']

function resize() {
  const el = area.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 120)}px`
}

function applyChip(chip: string) {
  text.value = chip
  void nextTick(resize)
  area.value?.focus()
}

async function onSend() {
  const value = text.value.trim()
  if (!value || session.sending) return
  text.value = ''
  void nextTick(resize)
  await sendMessage(value)
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    void onSend()
  }
}
</script>

<template>
  <div class="composer">
    <div class="composer-inner">
      <div class="chips">
        <button
          v-for="chip in chips"
          :key="chip"
          type="button"
          class="chip"
          :disabled="session.sending"
          @click="applyChip(chip)"
        >
          {{ chip }}
        </button>
      </div>
      <div class="composer-box">
        <textarea
          ref="area"
          v-model="text"
          rows="1"
          placeholder="提出策略目标，或在口径不明确时说明是百分点还是相对变化…"
          :disabled="session.sending"
          @input="resize"
          @keydown="onKeydown"
        />
        <button type="button" class="send" :disabled="session.sending || !text.trim()" aria-label="发送" @click="onSend">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </button>
      </div>
      <div class="composer-hint">
        数字只来自回测工具。保存版本与切换基准须由分析师确认。
        办理会话保存在 API 进程内存中，重启后端后失效。
        <template v-if="connection.health === 'down'">当前无法连接到后端。</template>
      </div>
    </div>
  </div>
</template>
