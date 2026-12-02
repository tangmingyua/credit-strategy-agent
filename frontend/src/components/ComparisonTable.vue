<script setup lang="ts">
import { computed } from 'vue'

import type { ComparisonRow, ComparisonView } from '../api/types'
import { session } from '../stores/session'
import { formatDeltaRate, formatInt, formatRate } from '../utils/format'
import { formatStrategyRules, strategyDisplayName } from '../utils/rules'

const props = defineProps<{
  view: ComparisonView
  selectable?: boolean
}>()

const selectedId = computed(() => session.selectedCandidateId)

function isSelected(row: ComparisonRow): boolean {
  return props.selectable && row.role === 'candidate' && row.id === selectedId.value
}

function selectRow(row: ComparisonRow) {
  if (!props.selectable || row.role !== 'candidate') return
  session.selectedCandidateId = row.id
}

function barWidth(value: number | null): string {
  if (value == null) return '0%'
  return `${Math.max(0, Math.min(100, value * 100))}%`
}

function ruleText(row: ComparisonRow): string {
  const rules = formatStrategyRules(row.strategy)
  if (rules.length) return rules.join('；')
  return ''
}
</script>

<template>
  <div class="card">
    <h3>对照结果</h3>
    <p class="card-desc">
      母集 {{ view.dataset_id }} · 标签口径 {{ view.label }}
      <template v-if="view.sample_size"> · 有效样本 {{ formatInt(view.sample_size) }}</template>
      。比率为 0–1 的比例，下表按百分数展示。数字全部来自回测工具，不是界面估算。
    </p>
    <p v-if="view.pass_rate_target != null || view.bad_rate_cap != null" class="sample-note">
      <template v-if="view.pass_rate_target != null">目标通过率 {{ formatRate(view.pass_rate_target) }}</template>
      <template v-if="view.bad_rate_cap != null"> · 坏账率上限 {{ formatRate(view.bad_rate_cap) }}</template>
    </p>
    <p v-for="(note, index) in view.notes ?? []" :key="index" class="sample-note">{{ note }}</p>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>方案</th>
            <th>通过件数</th>
            <th>通过率</th>
            <th>较基准</th>
            <th>通过样本坏账率</th>
            <th>较基准</th>
            <th>互换件数</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in view.rows"
            :key="row.id"
            :class="{ 'is-base': row.role === 'baseline', cand: row.role === 'candidate', 'is-pick': isSelected(row) }"
            @click="selectRow(row)"
          >
            <td>
              <span class="scheme-name">{{ row.strategy_name || strategyDisplayName(row.strategy, row.id) }}</span>
              <div v-if="row.role === 'baseline'" class="scheme-rule">基准</div>
              <div v-else-if="row.feasible === false" class="scheme-rule">不可行{{ row.infeasible_reason ? '：' + row.infeasible_reason : '' }}</div>
              <div v-else-if="ruleText(row)" class="scheme-rule">{{ ruleText(row) }}</div>
            </td>
            <td class="num">{{ formatInt(row.through_count) }} / {{ formatInt(row.sample_size) }}</td>
            <td class="num">{{ formatRate(row.pass_rate) }}</td>
            <td class="num">
              <span v-if="row.role === 'baseline'" class="delta-muted">—</span>
              <span v-else :class="row.delta_pass_rate ? 'delta-good' : 'delta-muted'">{{ formatDeltaRate(row.delta_pass_rate) }}</span>
            </td>
            <td class="num">{{ formatRate(row.bad_rate_among_through) }}</td>
            <td class="num">
              <span v-if="row.role === 'baseline'" class="delta-muted">—</span>
              <span v-else :class="row.delta_bad_rate_among_through ? 'delta-good' : 'delta-muted'">{{ formatDeltaRate(row.delta_bad_rate_among_through) }}</span>
            </td>
            <td class="num">
              <template v-if="row.swap_in_out != null || row.swap_out_in != null">
                出 {{ formatInt(row.swap_in_out) }} / 入 {{ formatInt(row.swap_out_in) }}
              </template>
              <template v-else>—</template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="charts">
      <div class="chart-card">
        <h4>通过率</h4>
        <div v-for="row in view.rows" :key="row.id + '-pass'" class="bar-row">
          <span class="label">{{ row.strategy_name }}</span>
          <div class="bar-track">
            <div class="bar-fill" :class="{ 'is-base': row.role === 'baseline' }" :style="{ width: barWidth(row.pass_rate) }" />
          </div>
          <span class="value">{{ formatRate(row.pass_rate) }}</span>
        </div>
        <div class="chart-caption">条长仅用于对照工具返回的通过率，不是另算的结果。</div>
      </div>
      <div class="chart-card">
        <h4>通过样本坏账率</h4>
        <div v-for="row in view.rows" :key="row.id + '-bad'" class="bar-row">
          <span class="label">{{ row.strategy_name }}</span>
          <div class="bar-track">
            <div class="bar-fill" :class="{ 'is-base': row.role === 'baseline' }" :style="{ width: barWidth(row.bad_rate_among_through) }" />
          </div>
          <span class="value">{{ formatRate(row.bad_rate_among_through) }}</span>
        </div>
        <div class="chart-caption">缺省值表示该方案无通过件或工具未返回该指标。</div>
      </div>
    </div>
    <details v-for="row in view.rows.filter((item) => item.compiled_expression)" :key="row.id + '-expr'" class="fold">
      <summary>{{ row.strategy_name }} 的编译表达式（默认收起）</summary>
      <pre class="code">{{ row.compiled_expression }}</pre>
    </details>
  </div>
</template>
