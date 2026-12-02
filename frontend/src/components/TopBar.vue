<script setup lang="ts">
import { computed, ref } from 'vue'

import { connection } from '../stores/connection'
import { session } from '../stores/session'
import { currentTheme, toggleTheme, type ThemeName } from '../stores/theme'

const theme = ref<ThemeName>(currentTheme())
const themeLabel = computed(() => (theme.value === 'dark' ? '浅色主题' : '深色主题'))

const STEP_DEFS = [
  { id: 'start', label: '开始' },
  { id: 'clarify', label: '澄清口径' },
  { id: 'running', label: '回测过程' },
  { id: 'results', label: '对照结果' },
  { id: 'saved', label: '确认保存' },
  { id: 'switched', label: '切换基准' },
] as const

const currentStepId = computed(() => {
  const status = session.status
  const types = new Set(session.events.map((event) => event.type))
  if (types.has('baseline_switched')) return 'switched'
  if (types.has('version_saved')) return 'switched'
  if (status === 'waiting_confirm') return 'saved'
  if (status === 'waiting_clarification') return 'clarify'
  if (status === 'running') return 'running'
  if (session.comparison) return 'results'
  if (status === 'idle' || status === 'created' || !session.sessionId) return 'start'
  if (status === 'completed' || status === 'failed' || status === 'round_capped') {
    return session.comparison ? 'results' : 'start'
  }
  return 'start'
})

const currentIndex = computed(() => STEP_DEFS.findIndex((step) => step.id === currentStepId.value))

const badge = computed(() => {
  if (connection.health === 'ok') return '已连接后端'
  if (connection.health === 'down') return '后端未连接'
  return '正在检测连接'
})

function onToggleTheme() {
  theme.value = toggleTheme()
}

function stepClass(index: number) {
  if (index === currentIndex.value) return 'is-current'
  if (index < currentIndex.value) return 'is-done'
  return ''
}
</script>

<template>
  <header class="topbar">
    <div class="brand">
      <div class="brand-mark" aria-hidden="true">策</div>
      <div class="brand-text">
        <div class="brand-name">信贷策略 Agent</div>
        <div class="brand-sub">策略分析师工作台</div>
      </div>
    </div>
    <div class="topbar-center">
      <nav class="steps" aria-label="当前办理阶段">
        <span
          v-for="(step, index) in STEP_DEFS"
          :key="step.id"
          class="step-btn"
          :class="stepClass(index)"
        >{{ step.label }}</span>
      </nav>
    </div>
    <div class="topbar-actions">
      <span class="badge">
        <i class="status-dot" :class="{ 'is-ok': connection.health === 'ok', 'is-down': connection.health === 'down' }" />
        {{ badge }}
      </span>
      <button type="button" class="icon-btn" :aria-pressed="theme === 'light'" @click="onToggleTheme">
        {{ themeLabel }}
      </button>
    </div>
  </header>
</template>
