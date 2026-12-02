<script setup lang="ts">
import { computed } from 'vue'

import { connection, probeConnection } from '../stores/connection'

const visible = computed(() => connection.health === 'down' || (connection.health === 'ok' && connection.ready === 'down'))
const warningOnly = computed(() => connection.health === 'ok' && connection.ready === 'down')
const text = computed(() => {
  if (connection.health === 'down') {
    return connection.message || '无法连接后端 API。请先启动 FastAPI（127.0.0.1:8000），再用本页的 Vite 开发服务访问。'
  }
  return connection.message || '策略库数据库暂不可用，左侧列表可能为空。'
})
</script>

<template>
  <div v-if="visible" class="connection-banner" :class="{ 'is-warn': warningOnly }" role="status">
    {{ text }}
    <button type="button" class="icon-btn" style="margin-left: 10px" :disabled="connection.checking" @click="probeConnection">
      重试
    </button>
  </div>
</template>
