/** 展示用格式化。通过率与坏账率在 API 中为 0–1 的比例。时间按分析师时区 Asia/Shanghai 显示。 */

const SHANGHAI = 'Asia/Shanghai'

export function formatRate(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return `${(value * 100).toFixed(digits)}%`
}

export function formatDeltaRate(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  const points = value * 100
  if (points === 0) return `0.00 pp`
  const sign = points > 0 ? '+' : '−'
  return `${sign}${Math.abs(points).toFixed(digits)} pp`
}

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return new Intl.NumberFormat('zh-CN').format(value)
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: SHANGHAI,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: SHANGHAI,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date)
}

export function deltaClass(value: number | null | undefined): 'delta-good' | 'delta-muted' {
  if (value === null || value === undefined || value === 0) return 'delta-muted'
  return 'delta-good'
}
