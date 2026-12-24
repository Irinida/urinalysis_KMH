import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, Download, FileBarChart2, FilePlus2, ShieldAlert } from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { apiClient } from '../services/api'

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function ReportsPage({ onDataChanged }) {
  const [samples, setSamples] = useState([])
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [reports, setReports] = useState([])
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState(null)
  const [successMsg, setSuccessMsg] = useState(null)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [sRes, rRes] = await Promise.all([
        apiClient.listSamples({ limit: 200 }),
        apiClient.listReports(),
      ])
      const list = sRes.items || []
      setSamples(list)
      setSelectedSampleId((prev) => (prev && list.some((s) => s.sample_id === prev) ? prev : list[0]?.sample_id || ''))
      setReports(rRes || [])
    } catch (err) {
      setError(err.message || 'Unable to load reports or samples.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  const handleGenerate = async () => {
    if (!selectedSampleId || generating) return
    setGenerating(true)
    setError(null)
    setSuccessMsg(null)
    try {
      const generated = await apiClient.generateReport(selectedSampleId)
      setSuccessMsg(`Generated PDF report ${generated.filename} (${formatBytes(generated.file_size_bytes)}).`)
      await loadData()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to generate PDF report.')
    } finally {
      setGenerating(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <p className="text-xs text-amber-900 leading-relaxed font-medium">
          This is a research decision-support prototype. Outputs are not a confirmed clinical
          diagnosis and require appropriate professional review.
        </p>
      </div>

      {error && <ErrorBanner title="Reports Error" message={error} onRetry={loadData} />}

      {successMsg && (
        <div className="bg-teal-50 border border-teal-200 rounded-lg px-4 py-3 flex items-center gap-2 text-xs font-medium text-teal-800">
          <CheckCircle2 className="w-4 h-4 text-teal-600 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      <SectionCard
        title="Generate Offline PDF Research Report"
        subtitle="Compiles sample metadata, capture timestamps, IQA, pad detection, colour features, predictions, analyser comparison, decision status, warnings, and disclaimer"
      >
        <div className="p-5 flex flex-col sm:flex-row sm:items-end gap-4">
          <div className="flex-1 max-w-md">
            <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5">
              Select Coded Sample ID
            </label>
            <select
              value={selectedSampleId}
              onChange={(e) => setSelectedSampleId(e.target.value)}
              disabled={samples.length === 0 || loading}
              className="w-full px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-sm text-navy-900"
            >
              {samples.length === 0 ? (
                <option value="">No samples available</option>
              ) : (
                samples.map((s) => (
                  <option key={s.sample_id} value={s.sample_id}>
                    {s.sample_id} ({s.sample_status})
                  </option>
                ))
              )}
            </select>
          </div>
          <button
            type="button"
            onClick={handleGenerate}
            disabled={!selectedSampleId || generating}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-60"
          >
            <FilePlus2 className="w-4 h-4" />
            {generating ? 'Generating PDF…' : 'Generate PDF Report'}
          </button>
        </div>
      </SectionCard>

      <SectionCard
        title={`Generated Research Reports (${reports.length})`}
        subtitle="Stored offline under data/exports/reports/"
      >
        {loading ? (
          <div className="py-10 text-center text-sm text-slate-500">Loading reports…</div>
        ) : reports.length === 0 ? (
          <EmptyState
            icon={FileBarChart2}
            title="No PDF reports generated yet"
            description="Select a registered sample above and click Generate PDF Report to create a structured offline A4 report."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="lab-table-head px-4 py-2.5">Report File</th>
                  <th className="lab-table-head px-4 py-2.5">Sample ID</th>
                  <th className="lab-table-head px-4 py-2.5">Size</th>
                  <th className="lab-table-head px-4 py-2.5">Generated At</th>
                  <th className="lab-table-head px-4 py-2.5 text-right">Download</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((rep) => (
                  <tr key={rep.filename}>
                    <td className="lab-table-cell font-mono text-xs text-navy-900">{rep.filename}</td>
                    <td className="lab-table-cell font-mono text-xs">{rep.sample_id}</td>
                    <td className="lab-table-cell font-mono text-xs text-slate-600">{formatBytes(rep.file_size_bytes)}</td>
                    <td className="lab-table-cell font-mono text-[11px] text-slate-500">{new Date(rep.generated_at).toLocaleString()}</td>
                    <td className="lab-table-cell text-right">
                      <a
                        href={apiClient.getReportDownloadUrl(rep.download_url)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-xs font-medium text-navy-800"
                      >
                        <Download className="w-3.5 h-3.5 text-teal-600" />
                        Download PDF
                      </a>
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
