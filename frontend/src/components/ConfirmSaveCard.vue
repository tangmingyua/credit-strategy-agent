<script setup lang="ts">
import { computed, reactive, watch } from 'vue'

import type { PendingCandidate } from '../api/types'
import { library } from '../stores/library'
import { saveCandidate, session } from '../stores/session'
import { formatStrategyRules, strategyDisplayName } from '../utils/rules'

const props = defineProps<{
  active: boolean
}>()

const form = reactive({
  mode: 'new' as 'new' | 'existing',
  strategyName: '',
  description: '',
  strategyId: '',
  comment: '',
})

const candidates = computed(() => session.pendingCandidates)

const selected = computed<PendingCandidate | undefined>(() =>
  candidates.value.find((item) => item.id === session.selectedCandidateId) ?? candidates.value[0],
)

watch(
  candidates,
  (list) => {
    if (list.length && !list.some((item) => item.id === session.selectedCandidateId)) {
      session.selectedCandidateId = list[0].id
    }
    if (selected.value && !form.strategyName) {
      form.strategyName = strategyDisplayName(selected.value.strategy, '')
    }
    if (!form.strategyId && library.strategies[0]) {
      form.strategyId = library.strategies[0].id
    }
  },
  { immediate: true },
)

const canSubmit = computed(() => {
  if (!props.active || session.confirmBusy || !selected.value) return false
  if (form.mode === 'new') return Boolean(form.strategyName.trim())
  return Boolean(form.strategyId)
})

async function onConfirm() {
  if (!canSubmit.value || !selected.value) return
  await saveCandidate({
    candidate_id: selected.value.id,
    strategy_id: form.mode === 'existing' ? form.strategyId : null,
    strategy_name: form.mode === 'new' ? form.strategyName.trim() : null,
    description: form.mode === 'new' ? form.description.trim() || null : null,
    comment: form.comment.trim() || null,
  })
}
</script>

<template>
  <div class="card save-slot">
    <h3>确认后保存策略版本</h3>
    <p class="card-desc">
      保存必须由分析师点击确认。模型不能自行写入策略库，确认后也只会追加版本，不会自动切换基准。
    </p>
    <div v-if="!candidates.length" class="empty-hint">当前办理没有待确认的候选。</div>
    <template v-else>
      <div class="field">
        <label for="candidate">选择要保存的候选</label>
        <select id="candidate" v-model="session.selectedCandidateId" :disabled="!active">
          <option v-for="item in candidates" :key="item.id" :value="item.id">
            {{ strategyDisplayName(item.strategy, item.id) }}
          </option>
        </select>
      </div>
      <ol v-if="selected" class="rule-list">
        <li v-for="(rule, index) in formatStrategyRules(selected.strategy)" :key="index">{{ rule }}</li>
      </ol>
      <div class="btn-row" style="margin: 10px 0">
        <button type="button" class="btn" :class="{ 'btn-primary': form.mode === 'new' }" :disabled="!active" @click="form.mode = 'new'">
          新建策略
        </button>
        <button type="button" class="btn" :class="{ 'btn-primary': form.mode === 'existing' }" :disabled="!active || !library.strategies.length" @click="form.mode = 'existing'">
          追加到已有策略
        </button>
      </div>
      <div v-if="form.mode === 'new'" class="field">
        <label for="strategyName">新策略名称</label>
        <input id="strategyName" v-model="form.strategyName" :disabled="!active" placeholder="例如：A 客群准入" />
      </div>
      <div v-if="form.mode === 'new'" class="field">
        <label for="description">说明（可选）</label>
        <input id="description" v-model="form.description" :disabled="!active" />
      </div>
      <div v-else class="field">
        <label for="strategyId">已有策略</label>
        <select id="strategyId" v-model="form.strategyId" :disabled="!active">
          <option v-for="item in library.strategies" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </div>
      <div class="field">
        <label for="comment">人工备注（不可执行）</label>
        <input id="comment" v-model="form.comment" :disabled="!active" />
      </div>
      <div class="btn-row">
        <button type="button" class="btn btn-primary" :disabled="!canSubmit" @click="onConfirm">
          {{ session.confirmBusy ? '正在保存…' : '确认保存' }}
        </button>
      </div>
    </template>
  </div>
</template>
