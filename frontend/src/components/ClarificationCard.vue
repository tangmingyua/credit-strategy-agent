<script setup lang="ts">
import type { HarnessEvent } from '../api/types'
import { sendMessage, session } from '../stores/session'

const props = defineProps<{
  event: HarnessEvent
  active: boolean
}>()

async function choose(text: string) {
  if (!props.active || session.sending) return
  await sendMessage(text)
}
</script>

<template>
  <div class="card">
    <h3>需要先澄清口径</h3>
    <p class="card-desc">
      {{ event.message }}
      未选择前，系统不会默认某一种单位，也不会据此编造目标通过率。
    </p>
    <div class="options">
      <button
        type="button"
        class="opt"
        :disabled="!active || session.sending"
        @click="choose('按百分点收紧（percentage_point），不是相对变化。')"
      >
        <span class="opt-title">按百分点</span>
        <span class="opt-sub">单位为 percentage_point。将这条说明发给办理循环，由模型按已确认口径继续。</span>
      </button>
      <button
        type="button"
        class="opt"
        :disabled="!active || session.sending"
        @click="choose('按相对变化收紧（relative），不是百分点。')"
      >
        <span class="opt-title">按相对变化</span>
        <span class="opt-sub">单位为 relative。将这条说明发给办理循环，由模型按已确认口径继续。</span>
      </button>
    </div>
  </div>
</template>
