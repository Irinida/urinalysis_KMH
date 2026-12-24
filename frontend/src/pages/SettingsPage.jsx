import { useState } from 'react'
import { CheckCircle2, RefreshCw, XCircle } from 'lucide-react'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { API_BASE_DISPLAY, apiClient } from '../services/api'

export function SettingsPage({ health, overview, onRefresh }) {
  const [diagResult, setDiagResult] = useState(null)
  const [testing, setTesting] = useState(false)

  const runDiagnostics = async () => {
    setTesting(true)
    try {
      const [live, detailed, db] = await Promise.all([
        apiClient.getLiveness(),
        apiClient.getHealth(),
        apiClient.getDatabaseHealth(),
      ])
      setDiagResult({ ok: true, live, detailed, db, checkedAt: new Date() })
      onRefresh?.()
    } catch (err) {
      setDiagResult({ ok: false, error: err.message, checkedAt: new Date() })
    } finally {
      setTesting(false)
    }
  }

  return (
    <div className="space-y-6">
      <SectionCard
        title="Environment & Connection Settings"
        subtitle="Read-only view of the active local offline-first runtime configuration"
      >
        <div className="divide-y divide-slate-100">
          <div className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm text-slate-600">API Transport</span>
            <code className="font-mono text-xs bg-slate-100 text-navy-900 px-2.5 py-1 rounded">
              {API_BASE_DISPLAY}
            </code>
          </div>
          <div className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm text-slate-600">Application Service</span>
            <span className="text-sm font-medium text-navy-900">
              {health?.service || 'Not connected'}
            </span>
          </div>
          <div className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm text-slate-600">Environment / Version</span>
            <span className="font-mono text-xs text-navy-900">
              {health ? `${health.environment} · v${health.version}` : '—'}
            </span>
          </div>
          <div className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm text-slate-600">SQLite Database Path</span>
            <code className="font-mono text-xs bg-slate-100 text-navy-900 px-2.5 py-1 rounded">
              {overview?.database?.database_path || 'data/nalam_thedi.db'}
            </code>
          </div>
          <div className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm text-slate-600">Operating Mode</span>
            <StatusBadge label="Offline-First (Local)" tone="teal" />
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Backend & Database Diagnostics"
        subtitle="Verify live HTTP communication across all foundation health-check endpoints"
        action={
          <button
            type="button"
            onClick={runDiagnostics}
            disabled={testing}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-60 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${testing ? 'animate-spin' : ''}`} />
            Run Health Check
          </button>
        }
      >
        <div className="p-5">
          {!diagResult ? (
            <p className="text-sm text-slate-500">
              Click <span className="font-medium text-navy-900">Run Health Check</span> to probe{' '}
              <code className="font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded">/health</code>,{' '}
              <code className="font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded">/api/v1/health</code>, and{' '}
              <code className="font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded">/api/v1/health/db</code>.
            </p>
          ) : diagResult.ok ? (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-teal-700 text-sm font-medium">
                <CheckCircle2 className="w-4 h-4" />
                <span>
                  All 3 endpoints responded successfully ({diagResult.checkedAt.toLocaleTimeString()}).
                </span>
              </div>
              <pre className="text-xs font-mono bg-slate-50 border border-lab-border rounded-md p-3.5 overflow-x-auto text-slate-700">
                {JSON.stringify(
                  {
                    '/health': diagResult.live,
                    '/api/v1/health/db': diagResult.db,
                    '/api/v1/health (status)': diagResult.detailed.status,
                  },
                  null,
                  2,
                )}
              </pre>
            </div>
          ) : (
            <div className="flex items-start gap-2.5 text-rose-700 text-sm">
              <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>Diagnostics failed: {diagResult.error}</span>
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  )
}
