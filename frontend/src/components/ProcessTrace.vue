<script setup lang="ts">
import type { HarnessEvent } from '../api/types'

const props = defineProps<{
  events: HarnessEvent[]
  pending?: boolean
}>()

function label(event: HarnessEvent): string {
  return event.message
}

function isLast(index: number): boolean {
  return index === props.events.length - 1
}
</script>

<template>
  <div class="card">
    <h3>办理过程</h3>
    <p class="card-desc">过程来自后端 SSE 事件，不使用界面示例数据。</p>
    <ul class="process">
      <li
        v-for="(event, index) in events"
        :key="event.id || index"
        :class="{ 'is-done': !pending || !isLast(index), 'is-current': pending && isLast(index) }"
      >
        <span class="dot">{{ pending && isLast(index) ? '' : '✓' }}</span>
        <span>
          {{ label(event) }}
          <template v-if="event.tool && event.type === 'tool_finished' && event.result && typeof event.result === 'object' && 'message' in (event.result as object)">
            · {{ String((event.result as { message?: unknown }).message ?? '') }}
          </template>
        </span>
      </li>
    </ul>
    <details
      v-for="event in events.filter((item) => item.type === 'tool_finished')"
      :key="(event.id || event.tool) + '-raw'"
      class="fold"
    >
      <summary>工具 {{ event.tool }} 返回（默认收起）</summary>
      <pre class="code">{{ JSON.stringify(event.result ?? {}, null, 2) }}</pre>
    </details>
  </div>
</template>
