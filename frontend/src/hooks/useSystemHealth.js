import { useCallback, useEffect, useState } from 'react'
import { apiClient } from '../services/api'

export function useSystemHealth() {
  const [overview, setOverview] = useState(null)
  const [health, setHealth] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [lastChecked, setLastChecked] = useState(null)
  const [latencyMs, setLatencyMs] = useState(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    const start = performance.now()
    try {
      const [healthData, overviewData] = await Promise.all([
        apiClient.getHealth(),
        apiClient.getSystemOverview(),
      ])
      setLatencyMs(Math.round(performance.now() - start))
      setHealth(healthData)
      setOverview(overviewData)
      setLastChecked(new Date())
    } catch (err) {
      setLatencyMs(null)
      setHealth(null)
      setOverview(null)
      setError(err)
      setLastChecked(new Date())
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  const isConnected = Boolean(health && health.status === 'ok' && !error)

  return {
    overview,
    health,
    loading,
    error,
    lastChecked,
    latencyMs,
    isConnected,
    refresh,
  }
}
