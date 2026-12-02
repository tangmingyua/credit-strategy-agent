import { computed, reactive } from 'vue'

import { ApiError, getHealth, getReady } from '../api/client'

export type ProbeStatus = 'unknown' | 'ok' | 'down'

export const connection = reactive({
  health: 'unknown' as ProbeStatus,
  ready: 'unknown' as ProbeStatus,
  message: '',
  lastCheckedAt: '' as string,
  checking: false,
})

export const isApiReachable = computed(() => connection.health === 'ok')

export async function probeConnection(): Promise<void> {
  connection.checking = true
  try {
    await getHealth()
    connection.health = 'ok'
    connection.message = ''
    try {
      const ready = await getReady()
      connection.ready = ready.status === 'ready' ? 'ok' : 'down'
      if (connection.ready !== 'ok') {
        connection.message = '后端进程已启动，但策略库数据库暂不可用。左侧策略列表可能无法加载。'
      }
    } catch (err) {
      connection.ready = 'down'
      const detail = err instanceof ApiError ? err.message : '策略库数据库暂不可用。'
      connection.message = detail
    }
  } catch (err) {
    connection.health = 'down'
    connection.ready = 'unknown'
    connection.message =
      err instanceof ApiError
        ? err.message
        : '无法连接后端 API。请确认已启动 uvicorn（127.0.0.1:8000），并使用 Vite 开发服务访问本页。'
  } finally {
    connection.lastCheckedAt = new Date().toISOString()
    connection.checking = false
  }
}
