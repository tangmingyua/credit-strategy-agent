import type { ComparisonRow, ComparisonView, HarnessEvent } from '../api/types'

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && !Number.isNaN(value) ? value : null
}

function metricsToRow(
  metrics: Record<string, unknown>,
  extras: Partial<ComparisonRow> & Pick<ComparisonRow, 'id' | 'strategy_name' | 'role'>,
): ComparisonRow {
  return {
    id: extras.id,
    strategy_name: extras.strategy_name,
    role: extras.role,
    sample_size: asNumber(metrics.sample_size) ?? 0,
    through_count: asNumber(metrics.through_count) ?? 0,
    reject_count: asNumber(metrics.reject_count) ?? 0,
    manual_count: asNumber(metrics.manual_count) ?? 0,
    pass_rate: asNumber(metrics.pass_rate) ?? 0,
    bad_rate_among_through: asNumber(metrics.bad_rate_among_through),
    bad_count_among_through: asNumber(metrics.bad_count_among_through) ?? 0,
    compiled_expression: typeof metrics.compiled_expression === 'string' ? metrics.compiled_expression : extras.compiled_expression,
    feasible: extras.feasible,
    infeasible_reason: extras.infeasible_reason,
    source: extras.source,
    strategy: extras.strategy,
  }
}

export function comparisonFromCompareResult(result: Record<string, unknown>): ComparisonView | null {
  const rows = Array.isArray(result.rows) ? (result.rows as ComparisonRow[]) : []
  if (!result.dataset_id || rows.length === 0) return null
  return {
    source: 'compare',
    dataset_id: String(result.dataset_id),
    label: String(result.label ?? ''),
    sample_size: asNumber(result.sample_size) ?? rows[0]?.sample_size ?? 0,
    rate_unit: typeof result.rate_unit === 'string' ? result.rate_unit : undefined,
    rows,
  }
}

export function comparisonFromProposeResult(result: Record<string, unknown>): ComparisonView | null {
  const baseline = result.baseline
  const candidates = Array.isArray(result.candidates) ? result.candidates : []
  if (!result.dataset_id || !baseline || typeof baseline !== 'object') return null
  const baselineMetrics = baseline as Record<string, unknown>
  const rows: ComparisonRow[] = [
    metricsToRow(baselineMetrics, {
      id: 'baseline',
      strategy_name: String(baselineMetrics.strategy_name || '基准'),
      role: 'baseline',
      compiled_expression: typeof baselineMetrics.compiled_expression === 'string' ? baselineMetrics.compiled_expression : null,
    }),
  ]
  for (const raw of candidates) {
    if (!raw || typeof raw !== 'object') continue
    const item = raw as Record<string, unknown>
    const metrics = (item.metrics && typeof item.metrics === 'object' ? item.metrics : item) as Record<string, unknown>
    const strategy = item.strategy
    const nameFromStrategy =
      strategy && typeof strategy === 'object' && 'name' in strategy ? String((strategy as { name?: unknown }).name || '') : ''
    rows.push(
      metricsToRow(metrics, {
        id: String(item.id || nameFromStrategy || `candidate-${rows.length}`),
        strategy_name: nameFromStrategy || String(metrics.strategy_name || `候选 ${rows.length}`),
        role: 'candidate',
        compiled_expression: typeof item.compiled_expression === 'string' ? item.compiled_expression : null,
        feasible: typeof item.feasible === 'boolean' ? item.feasible : undefined,
        infeasible_reason: typeof item.infeasible_reason === 'string' ? item.infeasible_reason : null,
        source: typeof item.source === 'string' ? item.source : undefined,
        strategy: strategy && typeof strategy === 'object' ? (strategy as ComparisonRow['strategy']) : undefined,
      }),
    )
  }
  const notes = Array.isArray(result.notes) ? result.notes.filter((item): item is string => typeof item === 'string') : []
  return {
    source: 'propose',
    dataset_id: String(result.dataset_id),
    label: String(result.label ?? ''),
    sample_size: asNumber(result.sample_size) ?? asNumber(baselineMetrics.sample_size) ?? 0,
    rate_unit: typeof result.rate_unit === 'string' ? result.rate_unit : undefined,
    notes,
    pass_rate_target: asNumber(result.pass_rate_target),
    bad_rate_cap: asNumber(result.bad_rate_cap),
    rows,
  }
}

export function comparisonFromEvent(event: HarnessEvent): ComparisonView | null {
  if (event.type === 'comparison_ready' && event.result && typeof event.result === 'object') {
    return comparisonFromCompareResult(event.result as Record<string, unknown>)
  }
  if (event.type === 'tool_finished' && event.tool === 'propose_candidates' && event.result && typeof event.result === 'object') {
    return comparisonFromProposeResult(event.result as Record<string, unknown>)
  }
  if (event.type === 'tool_finished' && event.tool === 'compare_strategies' && event.result && typeof event.result === 'object') {
    return comparisonFromCompareResult(event.result as Record<string, unknown>)
  }
  return null
}
