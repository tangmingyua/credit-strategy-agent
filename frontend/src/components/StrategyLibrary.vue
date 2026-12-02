<script setup lang="ts">
import { computed } from 'vue'

import type { StrategyRecord, StrategyVersionSummary } from '../api/types'
import { ensureStrategyDetails, library } from '../stores/library'
import { formatDate } from '../utils/format'
import { formatStrategyRules } from '../utils/rules'

const emit = defineEmits<{
  requestBaseline: [payload: { strategyId: string; versionId: string; strategyName: string; versionNo: number }]
}>()

const primaryDataset = computed(() => library.datasets[0] ?? null)

function versionLabel(version: StrategyVersionSummary): string {
  return `v${version.version_no}`
}

function rulesOf(version: StrategyVersionSummary): string[] {
  return formatStrategyRules(version.rules_json)
}

function jsonOf(version: StrategyVersionSummary): string {
  if (!version.rules_json) return ''
  return JSON.stringify(version.rules_json, null, 2)
}

async function toggleVersion(strategy: StrategyRecord, version: StrategyVersionSummary) {
  library.openStrategyId = strategy.id
  if (library.openVersionId === version.id) {
    library.openVersionId = ''
    return
  }
  library.openVersionId = version.id
  await ensureStrategyDetails(strategy.id)
}

function requestBaseline(strategy: StrategyRecord, version: StrategyVersionSummary) {
  emit('requestBaseline', {
    strategyId: strategy.id,
    versionId: version.id,
    strategyName: strategy.name,
    versionNo: version.version_no,
  })
}

function versionsOf(strategy: StrategyRecord): StrategyVersionSummary[] {
  return [...strategy.versions].sort((a, b) => b.version_no - a.version_no)
}
</script>

<template>
  <aside class="sidebar">
    <div class="sidebar-scroll">
      <div class="section-label">数据与母集</div>
      <div v-if="library.datasetsError" class="dataset-card">
        <div class="k">回测母集</div>
        <div class="error-text">{{ library.datasetsError }}</div>
      </div>
      <div v-else-if="!library.datasetsLoaded" class="dataset-card">
        <div class="k">回测母集</div>
        <div class="v">正在加载…</div>
      </div>
      <div v-else-if="!primaryDataset" class="dataset-card">
        <div class="k">回测母集</div>
        <div class="v">暂无可用母集</div>
        <div class="hint">母集信息由后端 /tools/datasets 提供，界面不会编造样本量。</div>
      </div>
      <div v-else class="dataset-card">
        <div class="k">回测母集</div>
        <div class="v">{{ primaryDataset.name }}</div>
        <div class="hint">
          {{ primaryDataset.description }}
          <template v-if="primaryDataset.row_count != null">
            样本量 {{ primaryDataset.row_count.toLocaleString('zh-CN') }}
            <template v-if="primaryDataset.row_count_source">（{{ primaryDataset.row_count_source }}）</template>。
          </template>
          本页不连接生产数仓。
        </div>
      </div>

      <div class="section-label">策略库</div>
      <p v-if="library.strategiesError" class="error-text" style="padding: 0 8px">{{ library.strategiesError }}</p>
      <p v-else-if="!library.strategiesLoaded" class="empty-hint">正在加载策略库…</p>
      <p v-else-if="library.strategies.length === 0" class="empty-hint">
        策略库暂无已保存策略。办理中产生的候选须经分析师确认后才会写入。
      </p>
      <div
        v-for="strategy in library.strategies"
        :key="strategy.id"
        class="strategy"
      >
        <div class="strategy-head">
          <div class="strategy-name">{{ strategy.name }}</div>
          <div class="strategy-meta">
            当前基准
            <strong>
              <template v-if="strategy.baseline_version_id">
                {{
                  strategy.versions.find((item) => item.id === strategy.baseline_version_id)
                    ? 'v' + strategy.versions.find((item) => item.id === strategy.baseline_version_id)!.version_no
                    : '已设置'
                }}
              </template>
              <template v-else>未设置</template>
            </strong>
            · 共 {{ strategy.versions.length }} 个版本
          </div>
        </div>
        <div
          v-for="version in versionsOf(strategy)"
          :key="version.id"
          class="version"
          :class="{ 'is-open': library.openVersionId === version.id }"
          role="button"
          tabindex="0"
          @click="toggleVersion(strategy, version)"
          @keydown.enter="toggleVersion(strategy, version)"
        >
          <div class="version-row">
            <div>
              <div class="version-id">{{ versionLabel(version) }}</div>
              <div class="version-date">
                {{ formatDate(version.created_at) }}
                <template v-if="version.comment"> · {{ version.comment }}</template>
              </div>
            </div>
            <span class="pill" :class="{ 'is-base': version.id === strategy.baseline_version_id }">
              {{ version.id === strategy.baseline_version_id ? '基准' : '历史' }}
            </span>
          </div>
          <div class="version-detail" @click.stop>
            <ol v-if="rulesOf(version).length" class="rule-list">
              <li v-for="(rule, index) in rulesOf(version)" :key="index">{{ rule }}</li>
            </ol>
            <p v-else class="empty-hint">打开后将从后端读取规则详情。</p>
            <details v-if="jsonOf(version)" class="fold">
              <summary>结构化 JSON（默认收起）</summary>
              <pre class="code">{{ jsonOf(version) }}</pre>
            </details>
            <details v-if="version.compiled_expression" class="fold">
              <summary>编译后的回测表达式（默认收起）</summary>
              <pre class="code">{{ version.compiled_expression }}</pre>
            </details>
            <button
              v-if="version.id !== strategy.baseline_version_id"
              type="button"
              class="btn set-baseline"
              @click="requestBaseline(strategy, version)"
            >
              设为基准…
            </button>
          </div>
        </div>
      </div>
    </div>
    <div class="sidebar-footer">
      <strong>决策在分析师。</strong>
      不自动上线，也不会直接写入生产策略。通过率、坏样本率只来自回测工具返回的结果。
    </div>
  </aside>
</template>
