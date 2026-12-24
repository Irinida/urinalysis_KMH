import { useCallback, useEffect, useRef, useState } from 'react'
import {
  CheckCircle2,
  FileSpreadsheet,
  FlaskConical,
  GitCompareArrows,
  Play,
  Plus,
  ShieldAlert,
  Upload,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { apiClient } from '../services/api'

const AGREEMENT_BADGE = {
  AGREEMENT: { label: 'AGREEMENT', tone: 'teal' },
  DISCREPANCY: { label: 'DISCREPANCY', tone: 'rose' },
  NOT_COMPARABLE: { label: 'NOT_COMPARABLE', tone: 'amber' },
  REFERENCE_MISSING: { label: 'REFERENCE_MISSING', tone: 'slate' },
  AI_RESULT_MISSING: { label: 'AI_RESULT_MISSING', tone: 'amber' },
  PENDING_REVIEW: { label: 'PENDING_REVIEW', tone: 'navy' },
}

const REVIEW_BADGE = {
  REVIEW_REQUIRED: { label: 'Review Required', tone: 'amber' },
  NO_ACTION_REQUIRED: { label: 'No Action', tone: 'teal' },
  AWAITING_DATA: { label: 'Awaiting Data', tone: 'slate' },
}

function nowLocalInput() {
  const now = new Date()
  const offsetMs = now.getTimezoneOffset() * 60000
  return new Date(now.getTime() - offsetMs).toISOString().slice(0, 16)
}

export function AnalyserComparisonPage({ onDataChanged, onRegisterSample }) {
  const csvInputRef = useRef(null)

  const [samples, setSamples] = useState([])
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [inputMode, setInputMode] = useState('manual')

  const [analyserData, setAnalyserData] = useState({ total: 0, items: [] })
  const [validationData, setValidationData] = useState(null)
  const [loadingSamples, setLoadingSamples] = useState(true)
  const [loadingRecords, setLoadingRecords] = useState(false)

  // Manual entry state
  const [analyserModel, setAnalyserModel] = useState('')
  const [timestamp, setTimestamp] = useState(nowLocalInput())
  const [paramName, setParamName] = useState('')
  const [refResult, setRefResult] = useState('')
  const [refUnit, setRefUnit] = useState('')
  const [authorisedBy, setAuthorisedBy] = useState('')
  const [submittingManual, setSubmittingManual] = useState(false)

  // CSV import state
  const [csvAnalyserDefault, setCsvAnalyserDefault] = useState('')
  const [csvMapping, setCsvMapping] = useState('')
  const [csvResult, setCsvResult] = useState(null)
  const [importingCsv, setImportingCsv] = useState(false)

  const [comparing, setComparing] = useState(false)
  const [error, setError] = useState(null)
  const [successMsg, setSuccessMsg] = useState(null)

  const loadSamples = useCallback(async () => {
    setLoadingSamples(true)
    setError(null)
    try {
      const data = await apiClient.listSamples({ limit: 200 })
      const list = data.items || []
      setSamples(list)
      setSelectedSampleId((prev) => (prev && list.some((s) => s.sample_id === prev) ? prev : list[0]?.sample_id || ''))
    } catch (err) {
      setError(err.message || 'Unable to load samples.')
    } finally {
      setLoadingSamples(false)
    }
  }, [])

  useEffect(() => {
    loadSamples()
  }, [loadSamples])

  const loadSampleData = useCallback(async (sampleId) => {
    if (!sampleId) {
      setAnalyserData({ total: 0, items: [] })
      setValidationData(null)
      return
    }
    setLoadingRecords(true)
    try {
      const [refRes, valRes] = await Promise.all([
        apiClient.getSampleAnalyserRecords(sampleId),
        apiClient.getSampleValidation(sampleId),
      ])
      setAnalyserData(refRes)
      setValidationData(valRes)
    } catch (err) {
      setError(err.message || 'Failed to load analyser/validation records.')
    } finally {
      setLoadingRecords(false)
    }
  }, [])

  useEffect(() => {
    loadSampleData(selectedSampleId)
  }, [selectedSampleId, loadSampleData])

  const handleManualSubmit = async (e) => {
    e.preventDefault()
    if (!selectedSampleId || submittingManual) return
    setSubmittingManual(true)
    setError(null)
    setSuccessMsg(null)
    try {
      await apiClient.addManualAnalyserEntry({
        sample_id: selectedSampleId,
        analyser_model: analyserModel.trim(),
        measurement_timestamp: new Date(timestamp).toISOString(),
        parameter_name: paramName.trim(),
        reference_result: refResult.trim(),
        reference_unit_or_category: refUnit.trim(),
        authorised_by: authorisedBy.trim() || 'authorised_lab_user',
      })
      setSuccessMsg(`Saved manual analyser reference for ${selectedSampleId} (${paramName.trim()}).`)
      setParamName('')
      setRefResult('')
      await loadSampleData(selectedSampleId)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to save manual analyser entry.')
    } finally {
      setSubmittingManual(false)
    }
  }

  const handleCsvUpload = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file || importingCsv) return
    setImportingCsv(true)
    setError(null)
    setSuccessMsg(null)
    setCsvResult(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      if (csvAnalyserDefault.trim()) formData.append('analyser_model', csvAnalyserDefault.trim())
      if (csvMapping.trim()) formData.append('column_mapping', csvMapping.trim())
      const res = await apiClient.importAnalyserCsv(formData)
      setCsvResult(res)
      setSuccessMsg(`CSV processed: ${res.imported_count} imported, ${res.duplicate_count} duplicate(s), ${res.rejected_count} rejected.`)
      await loadSampleData(selectedSampleId)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'CSV import failed.')
    } finally {
      setImportingCsv(false)
    }
  }

  const handleCompare = async () => {
    if (!selectedSampleId || comparing) return
    setComparing(true)
    setError(null)
    setSuccessMsg(null)
    try {
      const res = await apiClient.compareSampleWithAnalyser(selectedSampleId)
      setValidationData(res)
      setSuccessMsg(`Comparison complete for ${selectedSampleId} (${res.summary.total} parameter(s) evaluated).`)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Validation comparison failed.')
    } finally {
      setComparing(false)
    }
  }

  const summary = validationData?.summary || {}
  const valRecords = validationData?.records || []

  return (
    <div className="space-y-6">
      <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <p className="text-xs text-amber-900 leading-relaxed">
          <strong className="uppercase tracking-wide">Reference Comparison Safeguard:</strong>{' '}
          Automated analyser measurements are <strong>not</strong> treated as infallible ground truth.
          AI predictions are never overwritten and model calibration is never updated automatically
          from discrepancies. Incompatible units/categories are flagged as{' '}
          <code className="font-mono">NOT_COMPARABLE</code>.
        </p>
      </div>

      {error && <ErrorBanner title="Analyser Comparison Issue" message={error} onRetry={loadSamples} />}

      {successMsg && (
        <div className="bg-teal-50 border border-teal-200 rounded-lg px-4 py-3 flex items-center gap-2 text-xs font-medium text-teal-800">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-teal-600" />
          <span>{successMsg}</span>
        </div>
      )}

      {loadingSamples ? (
        <div className="lab-card py-12 text-center text-sm text-slate-500">Loading samples…</div>
      ) : samples.length === 0 ? (
        <SectionCard title="Automated Analyser Comparison">
          <EmptyState
            icon={FlaskConical}
            title="No registered samples available"
            description="Register a coded sample before importing automated analyser reference measurements or running comparison."
            footer={
              <button
                type="button"
                onClick={onRegisterSample}
                className="px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium"
              >
                Register Sample First
              </button>
            }
          />
        </SectionCard>
      ) : (
        <>
          <div className="lab-card p-4 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3 min-w-0 flex-1 max-w-md">
              <label className="text-xs font-semibold uppercase tracking-wide text-slate-600 shrink-0">
                Sample ID
              </label>
              <select
                value={selectedSampleId}
                onChange={(e) => {
                  setSelectedSampleId(e.target.value)
                  setSuccessMsg(null)
                }}
                className="flex-1 px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-sm text-navy-900"
              >
                {samples.map((s) => (
                  <option key={s.sample_id} value={s.sample_id}>
                    {s.sample_id} ({s.sample_status})
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={handleCompare}
              disabled={!selectedSampleId || comparing}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-xs font-medium disabled:opacity-60"
            >
              <Play className="w-3.5 h-3.5" />
              {comparing ? 'Comparing…' : 'Run Comparison'}
            </button>
          </div>

          <SectionCard
            title="Import Analyser Reference Data"
            subtitle="Enter authorised measurements manually or import a configurable UTF-8 CSV file"
            action={
              <div className="flex rounded-md border border-lab-border overflow-hidden text-xs">
                <button
                  type="button"
                  onClick={() => setInputMode('manual')}
                  className={`px-3 py-1.5 font-medium ${inputMode === 'manual' ? 'bg-navy-800 text-white' : 'bg-white text-slate-600'}`}
                >
                  Manual Entry
                </button>
                <button
                  type="button"
                  onClick={() => setInputMode('csv')}
                  className={`px-3 py-1.5 font-medium ${inputMode === 'csv' ? 'bg-navy-800 text-white' : 'bg-white text-slate-600'}`}
                >
                  CSV Import
                </button>
              </div>
            }
          >
            {inputMode === 'manual' ? (
              <form onSubmit={handleManualSubmit} className="p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Analyser Model *</label>
                  <input
                    type="text"
                    required
                    value={analyserModel}
                    onChange={(e) => setAnalyserModel(e.target.value)}
                    placeholder="Confirmed lab analyser model"
                    className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Measurement Timestamp *</label>
                  <input
                    type="datetime-local"
                    required
                    value={timestamp}
                    onChange={(e) => setTimestamp(e.target.value)}
                    className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Parameter Name *</label>
                  <input
                    type="text"
                    required
                    value={paramName}
                    onChange={(e) => setParamName(e.target.value)}
                    placeholder="Exact laboratory parameter name"
                    className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Reference Result *</label>
                  <input
                    type="text"
                    required
                    value={refResult}
                    onChange={(e) => setRefResult(e.target.value)}
                    placeholder="Measured value or category"
                    className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Unit or Category Type *</label>
                  <input
                    type="text"
                    required
                    value={refUnit}
                    onChange={(e) => setRefUnit(e.target.value)}
                    placeholder="e.g. mg/dL or category"
                    className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">Authorised By</label>
                  <input
                    type="text"
                    value={authorisedBy}
                    onChange={(e) => setAuthorisedBy(e.target.value)}
                    placeholder="Lab staff role / code"
                    className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                  />
                </div>
                <div className="sm:col-span-2 lg:col-span-3 flex justify-end">
                  <button
                    type="submit"
                    disabled={submittingManual}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-60"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    {submittingManual ? 'Saving…' : 'Add Reference Entry'}
                  </button>
                </div>
              </form>
            ) : (
              <div className="p-5 space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">
                      Default Analyser Model (optional)
                    </label>
                    <input
                      type="text"
                      value={csvAnalyserDefault}
                      onChange={(e) => setCsvAnalyserDefault(e.target.value)}
                      placeholder="Used if analyser_model column is blank"
                      className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1">
                      Custom Column Mapping JSON (optional)
                    </label>
                    <input
                      type="text"
                      value={csvMapping}
                      onChange={(e) => setCsvMapping(e.target.value)}
                      placeholder='{"sample_id":"SID","reference_result":"Value"}'
                      className="w-full px-3 py-2 rounded-md border border-lab-border font-mono text-xs text-navy-900"
                    />
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-50 border border-dashed border-slate-300 rounded-md p-4">
                  <p className="text-xs text-slate-600">
                    Default CSV headers: <code className="font-mono">sample_id, analyser_model, measurement_timestamp, parameter_name, reference_result, reference_unit_or_category</code>
                  </p>
                  <button
                    type="button"
                    onClick={() => csvInputRef.current?.click()}
                    disabled={importingCsv}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-60"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    {importingCsv ? 'Importing…' : 'Select CSV File'}
                  </button>
                  <input ref={csvInputRef} type="file" accept=".csv,text/csv" onChange={handleCsvUpload} className="hidden" />
                </div>

                {csvResult?.errors?.length > 0 && (
                  <div className="border border-amber-200 bg-amber-50 rounded-md p-3 text-xs space-y-1">
                    <p className="font-semibold text-amber-900">Row Warnings / Rejections ({csvResult.errors.length})</p>
                    <ul className="list-disc pl-5 text-amber-800 space-y-0.5">
                      {csvResult.errors.map((err, idx) => (
                        <li key={idx}>Row {err.row_number}: {err.reason}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </SectionCard>

          <SectionCard
            title={`Validation Comparison — ${selectedSampleId}`}
            subtitle={validationData ? `Rule version: ${validationData.rule_version}` : 'AI result vs automated analyser reference'}
          >
            {valRecords.length > 0 && (
              <div className="px-5 py-3 border-b border-slate-100 bg-slate-50/70 flex flex-wrap gap-2">
                <StatusBadge label={`Agreement: ${summary.AGREEMENT || 0}`} tone="teal" />
                <StatusBadge label={`Discrepancy: ${summary.DISCREPANCY || 0}`} tone="rose" />
                <StatusBadge label={`Not Comparable: ${summary.NOT_COMPARABLE || 0}`} tone="amber" />
                <StatusBadge label={`AI Missing: ${summary.AI_RESULT_MISSING || 0}`} tone="amber" />
                <StatusBadge label={`Ref Missing: ${summary.REFERENCE_MISSING || 0}`} tone="slate" />
                <StatusBadge label={`Pending Review: ${summary.PENDING_REVIEW || 0}`} tone="navy" />
              </div>
            )}

            {loadingRecords ? (
              <div className="py-10 text-center text-sm text-slate-500">Loading comparison records…</div>
            ) : valRecords.length === 0 ? (
              <EmptyState
                icon={GitCompareArrows}
                title="No comparison snapshot yet"
                description="Import analyser reference data and click Run Comparison to compare available AI predictions with analyser measurements."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead>
                    <tr>
                      <th className="lab-table-head px-4 py-2.5">Sample ID</th>
                      <th className="lab-table-head px-4 py-2.5">Parameter</th>
                      <th className="lab-table-head px-4 py-2.5">AI Result</th>
                      <th className="lab-table-head px-4 py-2.5">Analyser Result</th>
                      <th className="lab-table-head px-4 py-2.5">Agreement Status</th>
                      <th className="lab-table-head px-4 py-2.5">Discrepancy</th>
                      <th className="lab-table-head px-4 py-2.5">Review Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {valRecords.map((rec) => {
                      const agr = AGREEMENT_BADGE[rec.agreement_status] || { label: rec.agreement_status, tone: 'slate' }
                      const rev = REVIEW_BADGE[rec.review_status] || { label: rec.review_status, tone: 'slate' }
                      return (
                        <tr key={rec.validation_id}>
                          <td className="lab-table-cell font-mono text-xs">{rec.sample_id}</td>
                          <td className="lab-table-cell font-medium text-xs text-navy-900">{rec.parameter_name}</td>
                          <td className="lab-table-cell text-xs">{rec.ai_value ?? '—'}</td>
                          <td className="lab-table-cell text-xs">{rec.analyser_value ?? '—'}</td>
                          <td className="lab-table-cell"><StatusBadge label={agr.label} tone={agr.tone} /></td>
                          <td className="lab-table-cell text-xs font-medium">{rec.discrepancy ? 'Yes' : 'No'}</td>
                          <td className="lab-table-cell">
                            <div className="space-y-1">
                              <StatusBadge label={rev.label} tone={rev.tone} dot={false} />
                              {rec.comparison_notes && (
                                <p className="text-[11px] text-slate-500 max-w-xs leading-snug">{rec.comparison_notes}</p>
                              )}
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

          <SectionCard
            title={`Stored Analyser Reference Records (${analyserData.total})`}
            subtitle={`Imported CSV and manual entries linked to ${selectedSampleId}`}
          >
            {analyserData.items.length === 0 ? (
              <EmptyState
                icon={FileSpreadsheet}
                title="No analyser references recorded for this sample"
                description="Use Manual Entry or CSV Import above to add matched reference measurements."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead>
                    <tr>
                      <th className="lab-table-head px-4 py-2.5">Ref ID</th>
                      <th className="lab-table-head px-4 py-2.5">Analyser Model</th>
                      <th className="lab-table-head px-4 py-2.5">Parameter</th>
                      <th className="lab-table-head px-4 py-2.5">Result</th>
                      <th className="lab-table-head px-4 py-2.5">Unit / Category</th>
                      <th className="lab-table-head px-4 py-2.5">Source</th>
                      <th className="lab-table-head px-4 py-2.5">Measured At</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyserData.items.map((item) => (
                      <tr key={item.reference_id}>
                        <td className="lab-table-cell font-mono text-xs text-slate-500">{item.reference_id}</td>
                        <td className="lab-table-cell text-xs text-navy-900">{item.analyser_model}</td>
                        <td className="lab-table-cell font-medium text-xs">{item.parameter_name}</td>
                        <td className="lab-table-cell font-mono text-xs">{item.reference_result}</td>
                        <td className="lab-table-cell text-xs text-slate-600">{item.reference_unit_or_category}</td>
                        <td className="lab-table-cell"><StatusBadge label={item.source_type} tone="navy" dot={false} /></td>
                        <td className="lab-table-cell font-mono text-[11px] text-slate-500">
                          {item.measurement_timestamp ? new Date(item.measurement_timestamp).toLocaleString() : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        </>
      )}
    </div>
  )
}
