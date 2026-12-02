<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import Composer from './components/Composer.vue'
import ConfirmBaselineDialog from './components/ConfirmBaselineDialog.vue'
import ConnectionBanner from './components/ConnectionBanner.vue'
import ConversationPane from './components/ConversationPane.vue'
import StrategyLibrary from './components/StrategyLibrary.vue'
import TopBar from './components/TopBar.vue'
import { probeConnection } from './stores/connection'
import { loadLibrary } from './stores/library'
import { resetSession, session } from './stores/session'

const STATUS_LABELS: Record<string, string> = {
  idle: '尚未开始',
  created: '已创建',
  running: '办理进行中',
  waiting_clarification: '等待澄清口径',
  waiting_confirm: '等待确认保存',
  completed: '已得出结论',
  failed: '已失败',
  round_capped: '已达轮数上限',
}

const baselinePrompt = ref<{
  strategyId: string
  versionId: string
  strategyName: string
  versionNo: number
} | null>(null)

const statusLabel = computed(() => STATUS_LABELS[session.status] ?? session.status)
const sessionTitle = computed(() => (session.sessionId ? session.sessionId.slice(0, 8) : ''))

let timer: number | null = null

onMounted(async () => {
  await probeConnection()
  await loadLibrary()
  timer = window.setInterval(() => {
    void probeConnection()
  }, 15000)
})

onUnmounted(() => {
  if (timer != null) window.clearInterval(timer)
})

function onNewSession() {
  resetSession()
}
</script>

<template>
  <div class="app">
    <TopBar />
    <ConnectionBanner />
    <div class="shell">
      <StrategyLibrary @request-baseline="baselinePrompt = $event" />
      <main class="main">
        <div class="session-bar">
          <div v-if="session.sessionId" class="session-title">
            当前办理 <b>{{ sessionTitle }}</b>
            <span> · {{ statusLabel }}</span>
          </div>
          <div v-else class="session-title">尚未开始办理</div>
          <div class="session-actions">
            <button type="button" class="icon-btn" @click="onNewSession">新建办理</button>
          </div>
        </div>
        <ConversationPane />
        <Composer />
      </main>
    </div>
    <ConfirmBaselineDialog
      v-if="baselinePrompt"
      :strategy-id="baselinePrompt.strategyId"
      :version-id="baselinePrompt.versionId"
      :strategy-name="baselinePrompt.strategyName"
      :version-no="baselinePrompt.versionNo"
      @close="baselinePrompt = null"
    />
  </div>
</template>
