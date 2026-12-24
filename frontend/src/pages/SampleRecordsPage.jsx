import { useCallback, useEffect, useState } from 'react'
import {
  Eye,
  FlaskConical,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { SAMPLE_STATUS_OPTIONS } from '../constants/samples'
import { apiClient } from '../services/api'

const IMG_STATUS_META = {
  none: { label: 'None', tone: 'slate' },
  baseline_only: { label: 'Baseline', tone: 'navy' },
  reacted_only: { label: 'Reacted', tone: 'teal' },
  baseline_and_reacted: { label: 'Both Stages', tone: 'teal' },
}

const ANALYSIS_META = {
  not_started: { label: 'Not Started', tone: 'slate' },
  quality_pass: { label: 'Quality Pass', tone: 'teal' },
  quality_review: { label: 'Review Flag', tone: 'amber' },
}

const COMP_META = {
  not_run: { label: 'Not Run', tone: 'slate' },
  AGREEMENT: { label: 'AGREEMENT', tone: 'teal' },
  DISCREPANCY: { label: 'DISCREPANCY', tone: 'rose' },
  NOT_COMPARABLE: { label: 'NOT_COMPARABLE', tone: 'amber' },
  REFERENCE_MISSING: { label: 'REF_MISSING', tone: 'slate' },
  AI_RESULT_MISSING: { label: 'AI_MISSING', tone: 'amber' },
  PENDING_REVIEW: { label: 'PENDING', tone: 'navy' },
}

function reviewTone(status) {
  if (status === 'READY_FOR_PROFESSIONAL_REVIEW') return 'teal'
  if (status === 'INVALID_ANALYSIS') return 'rose'
  if (status === 'NOT_EVALUATED') return 'slate'
  return 'amber'
}

export function SampleRecordsPage({ onViewSample, onRegisterSample, onDataChanged }) {
  const [samples, setSamples] = useState([])
  const [total, setTotal] = useState(0)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [pendingDelete, setPendingDelete] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const loadSamples = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await apiClient.listSamples({
        search,
        status: statusFilter,
        limit: 100,
        offset: 0,
      })
      setSamples(data.items || [])
      setTotal(data.total || 0)
    } catch (err) {
      setError(err.message || 'Unable to load sample records.')
    } finally {
      setLoading(false)
    }
  }, [search, statusFilter])

  useEffect(() => {
    const timer = setTimeout(() => {
      loadSamples()
    }, 180)
    return () => clearTimeout(timer)
  }, [loadSamples])

  const handleConfirmDelete = async () => {
    if (!pendingDelete || deleting) return
    setDeleting(true)
    setError(null)
    try {
      await apiClient.deleteSample(pendingDelete)
      setPendingDelete(null)
      await loadSamples()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to delete sample.')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="space-y-5">
      {error && <ErrorBanner title="Sample Records Error" message={error} onRetry={loadSamples} />}

      <div className="lab-card p-4 flex flex-col md:flex-row md:items-center gap-3 justify-between">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 flex-1">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by Sample ID…"
              aria-label="Search by Sample ID"
              className="w-full pl-9 pr-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by sample status"
            className="px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900"
          >
            <option value="">All workflow statuses</option>
            {SAMPLE_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={loadSamples}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-xs font-medium text-navy-800 disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          <button
            type="button"
            onClick={onRegisterSample}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium"
          >
            <Plus className="w-3.5 h-3.5" />
            Register Sample
          </button>
        </div>
      </div>

      <SectionCard
        title="Sample Records"
        subtitle={`${total} coded sample record${total === 1 ? '' : 's'} with live acquisition, analysis, comparison, and decision status`}
      >
        {loading && samples.length === 0 ? (
          <div className="py-12 text-center text-sm text-slate-500">Loading sample records…</div>
        ) : samples.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title={search || statusFilter ? 'No matching samples found' : 'No samples registered yet'}
            description={
              search || statusFilter
                ? 'Try clearing your search or status filter.'
                : 'Register a coded urine sample with Roche strip metadata to begin.'
            }
            footer={
              !search && !statusFilter ? (
                <button
                  type="button"
                  onClick={onRegisterSample}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Register First Sample
                </button>
              ) : null
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="lab-table-head px-4 py-2.5">Sample ID</th>
                  <th className="lab-table-head px-4 py-2.5">Strip Information</th>
                  <th className="lab-table-head px-4 py-2.5">Image Acquisition</th>
                  <th className="lab-table-head px-4 py-2.5">Analysis Status</th>
                  <th className="lab-table-head px-4 py-2.5">Analyser Comparison</th>
                  <th className="lab-table-head px-4 py-2.5">Final Review Status</th>
                  <th className="lab-table-head px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {samples.map((sample) => {
                  const strip = sample.strips?.[0]
                  const imgMeta = IMG_STATUS_META[sample.image_acquisition_status] || { label: sample.image_acquisition_status || 'None', tone: 'slate' }
                  const anMeta = ANALYSIS_META[sample.analysis_status] || { label: sample.analysis_status || 'Not Started', tone: 'slate' }
                  const cmpMeta = COMP_META[sample.analyser_comparison_status] || { label: sample.analyser_comparison_status || 'Not Run', tone: 'slate' }
                  const revLabel = sample.final_review_status || 'NOT_EVALUATED'

                  return (
                    <tr key={sample.sample_id} className="hover:bg-slate-50/80 transition-colors">
                      <td className="lab-table-cell whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => onViewSample?.(sample.sample_id)}
                          className="font-mono text-xs font-semibold text-navy-800 hover:text-teal-700 hover:underline"
                        >
                          {sample.sample_id}
                        </button>
                      </td>
                      <td className="lab-table-cell text-xs">
                        {strip ? (
                          <div>
                            <p className="font-medium text-navy-900">{strip.brand} · {strip.strip_variant}</p>
                            <p className="font-mono text-[11px] text-slate-500">Lot {strip.lot_number} · Exp {strip.expiry_date}</p>
                          </div>
                        ) : '—'}
                      </td>
                      <td className="lab-table-cell whitespace-nowrap">
                        <StatusBadge label={imgMeta.label} tone={imgMeta.tone} />
                      </td>
                      <td className="lab-table-cell whitespace-nowrap">
                        <StatusBadge label={anMeta.label} tone={anMeta.tone} />
                      </td>
                      <td className="lab-table-cell whitespace-nowrap">
                        <StatusBadge label={cmpMeta.label} tone={cmpMeta.tone} />
                      </td>
                      <td className="lab-table-cell whitespace-nowrap">
                        <StatusBadge label={revLabel} tone={reviewTone(revLabel)} dot={false} />
                      </td>
                      <td className="lab-table-cell text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => onViewSample?.(sample.sample_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-lab-border bg-white text-xs font-medium text-navy-800 hover:bg-slate-100"
                          >
                            <Eye className="w-3.5 h-3.5" />
                            View
                          </button>
                          <button
                            type="button"
                            onClick={() => setPendingDelete(sample.sample_id)}
                            className="p-1.5 rounded text-slate-400 hover:text-rose-700 hover:bg-rose-50"
                            aria-label={`Delete sample ${sample.sample_id}`}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      {pendingDelete && (
        <div className="fixed inset-0 z-50 bg-navy-950/50 flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="bg-white border border-lab-border rounded-lg shadow-lg max-w-md w-full p-6 space-y-4">
            <h3 className="text-base font-semibold text-navy-900">Delete Sample Record?</h3>
            <p className="text-sm text-slate-600 leading-relaxed">
              This will permanently remove <code className="font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded font-semibold">{pendingDelete}</code> and cascade-delete linked records while preserving the audit trail.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setPendingDelete(null)} disabled={deleting} className="px-3.5 py-2 rounded-md border border-lab-border bg-white text-xs font-medium text-slate-700">
                Cancel
              </button>
              <button type="button" onClick={handleConfirmDelete} disabled={deleting} className="px-3.5 py-2 rounded-md bg-rose-600 hover:bg-rose-700 text-white text-xs font-medium disabled:opacity-60">
                {deleting ? 'Deleting…' : 'Confirm Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
