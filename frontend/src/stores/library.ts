import { reactive } from 'vue'

import { ApiError, getStrategy, listDatasets, listStrategies } from '../api/client'
import type { DatasetInfo, StrategyRecord } from '../api/types'

export const library = reactive({
  datasets: [] as DatasetInfo[],
  datasetsError: '' as string,
  datasetsLoaded: false,
  strategies: [] as StrategyRecord[],
  strategiesError: '' as string,
  strategiesLoaded: false,
  details: {} as Record<string, StrategyRecord>,
  loading: false,
  openStrategyId: '' as string,
  openVersionId: '' as string,
})

export async function refreshDatasets(): Promise<void> {
  try {
    library.datasets = await listDatasets()
    library.datasetsError = ''
  } catch (err) {
    library.datasets = []
    library.datasetsError = err instanceof ApiError ? err.message : '无法加载回测母集信息。'
  } finally {
    library.datasetsLoaded = true
  }
}

export async function refreshStrategies(): Promise<void> {
  try {
    library.strategies = await listStrategies()
    library.strategiesError = ''
    if (library.openStrategyId && !library.strategies.some((item) => item.id === library.openStrategyId)) {
      library.openStrategyId = library.strategies[0]?.id ?? ''
    }
    if (!library.openStrategyId && library.strategies[0]) {
      library.openStrategyId = library.strategies[0].id
    }
  } catch (err) {
    library.strategies = []
    library.strategiesError = err instanceof ApiError ? err.message : '无法加载策略库。'
  } finally {
    library.strategiesLoaded = true
  }
}

export async function loadLibrary(): Promise<void> {
  library.loading = true
  try {
    await Promise.all([refreshDatasets(), refreshStrategies()])
  } finally {
    library.loading = false
  }
}

export async function ensureStrategyDetails(strategyId: string): Promise<StrategyRecord | null> {
  if (library.details[strategyId]?.versions.some((item) => item.rules_json)) {
    return library.details[strategyId]
  }
  try {
    const detail = await getStrategy(strategyId)
    library.details[strategyId] = detail
    const index = library.strategies.findIndex((item) => item.id === strategyId)
    if (index >= 0) library.strategies[index] = { ...library.strategies[index], ...detail }
    return detail
  } catch (err) {
    library.strategiesError = err instanceof ApiError ? err.message : '无法读取策略详情。'
    return null
  }
}

export function strategyById(strategyId: string): StrategyRecord | undefined {
  return library.details[strategyId] ?? library.strategies.find((item) => item.id === strategyId)
}
