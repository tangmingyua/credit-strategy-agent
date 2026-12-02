/** 与后端 FastAPI 合约对齐的类型。比率字段为 0–1 的比例，展示时再换算为百分数。 */

export interface ApiErrorBody {
  ok?: boolean
  error_code?: string
  message?: string
  details?: Record<string, unknown>
}

export interface HealthResponse {
  status: string
  detail?: string
}

export interface DatasetFieldGuide {
  name: string
  meaning: string
}

export interface DatasetInfo {
  id: string
  name: string
  row_count: number | null
  row_count_source: string | null
  column_count: number | null
  description: string
  field_guide: DatasetFieldGuide[]
  cached: boolean
  hscredit_version: string | null
}

export type ConditionOperator =
  | 'eq'
  | 'ne'
  | 'gt'
  | 'gte'
  | 'lt'
  | 'lte'
  | 'in'
  | 'not_in'
  | 'between'
  | 'is_null'
  | 'is_not_null'

export interface Condition {
  field: string
  operator: ConditionOperator
  value?: unknown
}

export interface RuleTreatment {
  type: 'pass' | 'reject' | 'manual' | 'limit' | 'pricing'
  amount?: number | null
  rate?: number | null
}

export interface StrategyRule {
  id: string
  name: string
  conditions: Condition[]
  match?: 'all' | 'any'
  treatment: RuleTreatment
  comment?: string | null
}

export interface StrategyDocument {
  schema_version: 'v1'
  name: string
  description?: string | null
  rules: StrategyRule[]
  comment?: string | null
}

export interface StrategyVersionSummary {
  id: string
  version_no: number
  comment: string | null
  compiled_expression: string | null
  created_at: string | null
  rules_json?: StrategyDocument | Record<string, unknown>
}

export interface StrategyRecord {
  id: string
  name: string
  description: string | null
  baseline_version_id: string | null
  versions: StrategyVersionSummary[]
}

export interface PendingCandidate {
  id: string
  strategy: StrategyDocument | Record<string, unknown>
  compiled_expression: string | null
  comment: string | null
  source_tool: string | null
}

export type SessionStatus =
  | 'idle'
  | 'created'
  | 'running'
  | 'waiting_clarification'
  | 'waiting_confirm'
  | 'completed'
  | 'failed'
  | 'round_capped'

export interface SessionSnapshot {
  session_id: string
  status: SessionStatus | string
  assistant_text: string | null
  events: HarnessEvent[]
  pending_candidates: PendingCandidate[]
  created_at: string
  updated_at: string
}

export type HarnessEventType =
  | 'session_started'
  | 'user_message'
  | 'model_call_started'
  | 'model_call_finished'
  | 'tool_started'
  | 'tool_finished'
  | 'clarification_needed'
  | 'comparison_ready'
  | 'waiting_for_confirm'
  | 'assistant_message'
  | 'round_cap_reached'
  | 'session_completed'
  | 'session_failed'
  | 'version_saved'
  | 'baseline_switched'
  | 'stream_end'

export interface HarnessEvent {
  id?: string
  type: string
  message: string
  ts?: string
  session_id?: string
  content?: string
  round?: number
  tool?: string
  arguments?: unknown
  result?: unknown
  tool_call_id?: string
  has_tool_calls?: boolean
  error_code?: string
  candidate_ids?: string[]
  strategy_id?: string
  version_id?: string
  version_no?: number
  baseline_version_id?: string
  max_rounds?: number
}

export interface ComparisonRow {
  id: string
  strategy_name: string
  role: 'baseline' | 'candidate'
  sample_size: number
  through_count: number
  reject_count: number
  manual_count: number
  pass_rate: number
  bad_rate_among_through: number | null
  bad_count_among_through: number
  delta_through_count?: number | null
  delta_pass_rate?: number | null
  delta_bad_rate_among_through?: number | null
  swap_in_out?: number | null
  swap_out_in?: number | null
  compiled_expression?: string | null
  feasible?: boolean
  infeasible_reason?: string | null
  source?: string
  strategy?: StrategyDocument | Record<string, unknown>
}

export interface ComparisonView {
  source: 'compare' | 'propose'
  dataset_id: string
  label: string
  sample_size: number
  rate_unit?: string
  notes?: string[]
  pass_rate_target?: number | null
  bad_rate_cap?: number | null
  rows: ComparisonRow[]
}

export interface ConfirmSaveRequest {
  strategy_id?: string | null
  strategy_name?: string | null
  description?: string | null
  candidate_id?: string | null
  strategy?: StrategyDocument | null
  compiled_expression?: string | null
  comment?: string | null
}

export interface ConfirmSaveResponse {
  ok: boolean
  strategy: StrategyRecord
  version_id: string
  version_no: number
  compiled_expression?: string | null
}

export interface ConfirmBaselineRequest {
  strategy_id: string
  version_id: string
}

export interface ConfirmBaselineResponse {
  ok: boolean
  strategy_id: string
  baseline_version_id: string
}
