<script setup lang="ts">
import { computed } from 'vue'

import { session, switchBaseline } from '../stores/session'

const props = defineProps<{
  strategyId: string
  versionId: string
  strategyName: string
  versionNo: number
}>()

const emit = defineEmits<{
  close: []
}>()

const blocked = computed(() => !session.sessionId)

async function onConfirm() {
  if (blocked.value || session.confirmBusy) return
  await switchBaseline({
    strategy_id: props.strategyId,
    version_id: props.versionId,
  })
  emit('close')
}
</script>

<template>
  <div class="dialog-backdrop" @click.self="emit('close')">
    <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="baseline-title">
      <h3 id="baseline-title">确认切换基准</h3>
      <p class="card-desc">
        将「{{ strategyName }}」的基准切换为 v{{ versionNo }}。此操作必须由分析师确认，不会由模型自动执行。
      </p>
      <p v-if="blocked" class="notice is-error">
        切换基准接口挂在当次办理上，而办理会话只存在于 API 进程内存中。请先在本页开始一次办理；若刚刚重启过后端，需要重新发送一条消息后再试。
      </p>
      <p v-else-if="session.error" class="notice is-error">{{ session.error }}</p>
      <div class="btn-row">
        <button type="button" class="btn btn-primary" :disabled="blocked || session.confirmBusy" @click="onConfirm">
          {{ session.confirmBusy ? '正在切换…' : '确认切换基准' }}
        </button>
        <button type="button" class="btn btn-ghost" @click="emit('close')">取消</button>
      </div>
    </div>
  </div>
</template>
