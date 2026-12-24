import { useCallback, useEffect, useState } from 'react'
import { Activity, Lock, RefreshCw, Search } from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { apiClient } from '../services/api'

export function AuditHistoryPage() {
  const [data, setData] = useState({ total: 0, items: [], available_actions: [] })
  const [actionFilter, setActionFilter] = useState('')
  const [sampleSearch, setSampleSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const loadAudit = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await apiClient.listAuditLogs({
        action: actionFilter,
        sampleId: sampleSearch,
        limit: 200,
      })
      setData(res)
    } catch (err) {
      setError(err.message || 'Unable to load audit history.')
    } finally {
      setLoading(false)
    }
  }, [actionFilter, sampleSearch])

  useEffect(() => {
    const timer = setTimeout(() => {
      loadAudit()
    }, 180)
    return () => clearTimeout(timer)
  }, [loadAudit])

  return (
    <div className="space-y-5">
      <div className="bg-navy-50 border border-navy-100 rounded-lg px-4 py-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 text-xs text-navy-900">
          <Lock className="w-4 h-4 text-teal-700 shrink-0" />
          <span>
            <strong>Append-Only Audit Trail:</strong> Records sample registration, image uploads,
            image processing, predictions, analyser imports, comparisons, manual reviews, and report
            generation. Entries cannot be modified or deleted through the interface.
          </span>
        </div>
        <StatusBadge label="Read-Only" tone="navy" dot={false} />
      </div>

      {error && <ErrorBanner title="Audit Log Error" message={error} onRetry={loadAudit} />}

      <div className="lab-card p-4 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 flex-1">
          <div className="relative flex-1 max-w-sm">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={sampleSearch}
              onChange={(e) => setSampleSearch(e.target.value)}
              placeholder="Filter by Sample ID…"
              className="w-full pl-9 pr-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900"
            />
          </div>

          <select
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            className="px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900"
          >
            <option value="">All actions</option>
            {(data.available_actions || []).map((act) => (
              <option key={act} value={act}>
                {act}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          onClick={loadAudit}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-xs font-medium text-navy-800"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <SectionCard
        title={`Chronological Audit Trail (${data.total})`}
        subtitle="Backed by local SQLite audit_logs table"
      >
        {loading && data.items.length === 0 ? (
          <div className="py-10 text-center text-sm text-slate-500">Loading audit entries…</div>
        ) : data.items.length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No audit events match this filter"
            description="Laboratory and system actions will appear here chronologically as records are processed."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="lab-table-head px-4 py-2.5">ID</th>
                  <th className="lab-table-head px-4 py-2.5">Timestamp</th>
                  <th className="lab-table-head px-4 py-2.5">Action</th>
                  <th className="lab-table-head px-4 py-2.5">Sample / Entity</th>
                  <th className="lab-table-head px-4 py-2.5">Actor</th>
                  <th className="lab-table-head px-4 py-2.5">Details</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((event) => (
                  <tr key={event.id}>
                    <td className="lab-table-cell font-mono text-xs text-slate-400">{event.id}</td>
                    <td className="lab-table-cell font-mono text-[11px] whitespace-nowrap">
                      {new Date(event.created_at).toLocaleString()}
                    </td>
                    <td className="lab-table-cell">
                      <StatusBadge label={event.action} tone="navy" dot={false} />
                    </td>
                    <td className="lab-table-cell font-mono text-xs text-navy-900">
                      {event.entity_id || event.entity_type}
                    </td>
                    <td className="lab-table-cell text-xs text-slate-600">{event.actor}</td>
                    <td className="lab-table-cell text-xs text-slate-600 max-w-md">
                      {event.details || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </div>
  )
}
