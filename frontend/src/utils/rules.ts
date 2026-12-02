import type { Condition, ConditionOperator, StrategyDocument, StrategyRule } from '../api/types'

const OPERATORS: Record<ConditionOperator, string> = {
  eq: '=',
  ne: '≠',
  gt: '>',
  gte: '≥',
  lt: '<',
  lte: '≤',
  in: '属于',
  not_in: '不属于',
  between: '介于',
  is_null: '为空',
  is_not_null: '非空',
}

const TREATMENTS: Record<string, string> = {
  pass: '通过',
  reject: '拒绝',
  manual: '转人工',
  limit: '限额',
  pricing: '定价调整',
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (Array.isArray(value)) return value.map((item) => formatValue(item)).join('，')
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

export function formatCondition(condition: Condition): string {
  const op = OPERATORS[condition.operator] ?? condition.operator
  if (condition.operator === 'is_null' || condition.operator === 'is_not_null') {
    return `${condition.field} ${op}`
  }
  if (condition.operator === 'between' && Array.isArray(condition.value)) {
    return `${condition.field} ${op} ${formatValue(condition.value[0])} 与 ${formatValue(condition.value[1])}`
  }
  return `${condition.field} ${op} ${formatValue(condition.value)}`.trim()
}

export function formatRule(rule: StrategyRule): string {
  const joiner = rule.match === 'any' ? '或' : '且'
  const conditions = (rule.conditions || []).map(formatCondition).join(` ${joiner} `)
  const treatment = TREATMENTS[rule.treatment?.type] ?? rule.treatment?.type ?? ''
  const extras: string[] = []
  if (rule.treatment?.amount != null) extras.push(`额度 ${rule.treatment.amount}`)
  if (rule.treatment?.rate != null) extras.push(`利率/加点 ${rule.treatment.rate}`)
  const suffix = extras.length ? `（${extras.join('，')}）` : ''
  const head = rule.name ? `${rule.name}：` : ''
  return `${head}${conditions || '无条件'} → ${treatment}${suffix}`
}

export function isStrategyDocument(value: unknown): value is StrategyDocument {
  return Boolean(value && typeof value === 'object' && Array.isArray((value as StrategyDocument).rules))
}

export function formatStrategyRules(document: unknown): string[] {
  if (!isStrategyDocument(document)) return []
  return document.rules.map(formatRule)
}

export function strategyDisplayName(document: unknown, fallback = '未命名策略'): string {
  if (document && typeof document === 'object' && 'name' in document) {
    const name = (document as { name?: unknown }).name
    if (typeof name === 'string' && name.trim()) return name
  }
  return fallback
}
