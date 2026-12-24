import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  BrainCircuit,
  Camera,
  CheckCircle2,
  Download,
  Edit3,
  FileDown,
  FileSpreadsheet,
  GitCompareArrows,
  Palette,
  Play,
  Save,
  ScanLine,
  ShieldAlert,
  TestTube2,
  Trash2,
  X,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SampleStatusBadge } from '../components/common/SampleStatusBadge'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { ImageHistoryPanel } from '../components/images/ImageHistoryPanel'
import {
  ROCHE_STRIP_VARIANTS,
  SAMPLE_STATUS_OPTIONS,
  getTodayIsoDate,
} from '../constants/samples'
import { apiClient } from '../services/api'

const DETAIL_TABS = [
  { id: 'images', label: 'Images', icon: Camera },
  { id: 'vision', label: 'IQA & Detection', icon: ScanLine },
  { id: 'features', label: 'Colour Features', icon: Palette },
  { id: 'results', label: 'AI Predictions', icon: TestTube2 },
  { id: 'analyser', label: 'Analyser Refs', icon: FileSpreadsheet },
  { id: 'validation', label: 'Discrepancies', icon: GitCompareArrows },
  { id: 'quality', label: 'Quality Events', icon: ShieldAlert },
  { id: 'audit', label: 'Audit History', icon: Activity },
]

export function SampleDetailPage({ sampleId, onBack, onDeleted, onDataChanged, onAcquireImages }) {
  const [sample, setSample] = useState(null)
  const [imagesData, setImagesData] = useState({ total: 0, baseline_count: 0, reacted_count: 0, items: [] })
  const [visionResults, setVisionResults] = useState([])
  const [featuresData, setFeaturesData] = useState({ items: [] })
  const [analyserData, setAnalyserData] = useState({ total: 0, items: [] })
  const [validationData, setValidationData] = useState({ records: [], summary: {} })
  const [prediction, setPrediction] = useState(null)
  const [decision, setDecision] = useState(null)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [saveMessage, setSaveMessage] = useState(null)
  const [activeTab, setActiveTab] = useState('images')

  const [editing, setEditing] = useState(false)
  const [editStatus, setEditStatus] = useState('registered')
  const [editNotes, setEditNotes] = useState('')
  const [editVariant, setEditVariant] = useState('')
  const [editLot, setEditLot] = useState('')
  const [editExpiry, setEditExpiry] = useState('')
  const [saving, setSaving] = useState(false)

  const [predicting, setPredicting] = useState(false)
  const [evaluating, setEvaluating] = useState(false)
  const [generatingPdf, setGeneratingPdf] = useState(false)
  const [lastReport, setLastReport] = useState(null)

  // Manual review audit entry
  const [reviewer, setReviewer] = useState('')
  const [reviewOutcome, setReviewOutcome] = useState('verified')
  const [reviewNotes, setReviewNotes] = useState('')
  const [submittingReview, setSubmittingReview] = useState(false)

  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)

  const loadSample = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [data, imgData, featData, anlData, valData] = await Promise.all([
        apiClient.getSample(sampleId),
        apiClient.getSampleImages(sampleId),
        apiClient.getSampleFeatures(sampleId).catch(() => ({ items: [] })),
        apiClient.getSampleAnalyserRecords(sampleId).catch(() => ({ total: 0, items: [] })),
        apiClient.getSampleValidation(sampleId).catch(() => ({ records: [], summary: {} })),
      ])
      setSample(data)
      setImagesData(imgData)
      setFeaturesData(featData)
      setAnalyserData(anlData)
      setValidationData(valData)
      setEditStatus(data.sample_status)
      setEditNotes(data.research_notes || '')
      const primaryStrip = data.strips?.[0]
      if (primaryStrip) {
        setEditVariant(primaryStrip.strip_variant)
        setEditLot(primaryStrip.lot_number)
        setEditExpiry(primaryStrip.expiry_date)
      }

      const visList = await Promise.all(
        (imgData.items || []).map(async (img) => {
          try {
            return await apiClient.getVisionResults(img.image_id)
          } catch {
            return null
          }
        }),
      )
      setVisionResults(visList.filter(Boolean))

      apiClient.getSamplePredictions(sampleId).then(setPrediction).catch(() => setPrediction(null))
      apiClient.getDecision(sampleId).then(setDecision).catch(() => setDecision(null))
    } catch (err) {
      setError(err.message || 'Unable to load sample details.')
    } finally {
      setLoading(false)
    }
  }, [sampleId])

  useEffect(() => {
    loadSample()
  }, [loadSample])

  const handleSave = async (e) => {
    e.preventDefault()
    if (saving) return
    setSaving(true)
    setError(null)
    setSaveMessage(null)
    try {
      const primaryStrip = sample?.strips?.[0]
      const payload = {
        sample_status: editStatus,
        research_notes: editNotes.trim() || null,
        strip: primaryStrip
          ? {
              strip_id: primaryStrip.strip_id,
              strip_variant: editVariant.trim(),
              lot_number: editLot.trim(),
              expiry_date: editExpiry,
            }
          : undefined,
      }
      const updated = await apiClient.updateSample(sampleId, payload)
      setSample(updated)
      setEditing(false)
      setSaveMessage('Sample record updated successfully.')
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to update sample.')
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async () => {
    if (deleting) return
    setDeleting(true)
    setError(null)
    try {
      await apiClient.deleteSample(sampleId)
      onDataChanged?.()
      onDeleted?.()
    } catch (err) {
      setError(err.message || 'Failed to delete sample.')
      setDeleting(false)
    }
  }

  const handleDeleteImage = async (imageId) => {
    setError(null)
    try {
      await apiClient.deleteImage(imageId)
      await loadSample()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to delete image.')
    }
  }

  const handleRunPrediction = async () => {
    if (predicting) return
    setPredicting(true)
    setError(null)
    try {
      const pred = await apiClient.analyzeSamplePredictions(sampleId)
      setPrediction(pred)
      await loadSample()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Prediction request failed.')
    } finally {
      setPredicting(false)
    }
  }

  const handleEvaluateDecision = async () => {
    if (evaluating) return
    setEvaluating(true)
    setError(null)
    try {
      const dec = await apiClient.evaluateDecision(sampleId)
      setDecision(dec)
      await loadSample()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Decision evaluation failed.')
    } finally {
      setEvaluating(false)
    }
  }

  const handleGeneratePdf = async () => {
    if (generatingPdf) return
    setGeneratingPdf(true)
    setError(null)
    setSaveMessage(null)
    try {
      const rep = await apiClient.generateReport(sampleId)
      setLastReport(rep)
      setSaveMessage(`Generated PDF report: ${rep.filename}`)
      await loadSample()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'PDF report generation failed.')
    } finally {
      setGeneratingPdf(false)
    }
  }

  const handleRecordReview = async (e) => {
    e.preventDefault()
    if (submittingReview || !reviewer.trim() || !reviewNotes.trim()) return
    setSubmittingReview(true)
    setError(null)
    try {
      await apiClient.recordManualReview({
        sample_id: sampleId,
        reviewer: reviewer.trim(),
        outcome: reviewOutcome,
        notes: reviewNotes.trim(),
      })
      setReviewer('')
      setReviewNotes('')
      setSaveMessage('Manual review recorded in append-only audit trail.')
      await loadSample()
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to record manual review.')
    } finally {
      setSubmittingReview(false)
    }
  }

  if (loading) {
    return <div className="py-16 text-center text-sm text-slate-500">Loading sample details…</div>
  }

  if (!sample) {
    return (
      <div className="space-y-4">
        <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 text-sm font-medium text-navy-800 hover:text-teal-700">
          <ArrowLeft className="w-4 h-4" />
          Back to Sample Records
        </button>
        <ErrorBanner title="Sample Not Found" message={error || `Sample '${sampleId}' could not be loaded.`} />
      </div>
    )
  }

  const primaryStrip = sample.strips?.[0]
  const tabCounts = {
    images: imagesData?.total ?? 0,
    vision: visionResults.length,
    features: featuresData?.items?.length || 0,
    results: prediction?.parameters?.length || 0,
    analyser: analyserData?.total || 0,
    validation: validationData?.records?.length || 0,
    quality: sample.quality_events?.length || 0,
    audit: sample.audit_logs?.length || 0,
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <button type="button" onClick={onBack} className="p-2 rounded-md border border-lab-border bg-white text-slate-600 hover:bg-slate-50" aria-label="Back">
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-lg font-semibold font-mono text-navy-900 truncate">{sample.sample_id}</h2>
              <SampleStatusBadge status={sample.sample_status} />
            </div>
            <p className="text-xs text-slate-500 mt-0.5">Registered {new Date(sample.created_at).toLocaleString()}</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleGeneratePdf}
            disabled={generatingPdf}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-60"
          >
            <FileDown className="w-3.5 h-3.5" />
            {generatingPdf ? 'Generating…' : 'PDF Report'}
          </button>
          {onAcquireImages && (
            <button
              type="button"
              onClick={() => onAcquireImages(sample.sample_id)}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-xs font-medium"
            >
              <Camera className="w-3.5 h-3.5" />
              Add Images
            </button>
          )}
          <button
            type="button"
            onClick={() => { setEditing((p) => !p); setSaveMessage(null); setError(null) }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-xs font-medium text-navy-800"
          >
            {editing ? <X className="w-3.5 h-3.5" /> : <Edit3 className="w-3.5 h-3.5" />}
            {editing ? 'Cancel Edit' : 'Edit'}
          </button>
          <button
            type="button"
            onClick={() => setConfirmDelete(true)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-rose-200 bg-rose-50 hover:bg-rose-100 text-xs font-medium text-rose-700"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Delete
          </button>
        </div>
      </div>

      {saveMessage && (
        <div className="bg-teal-50 border border-teal-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs font-medium text-teal-800">
          <span className="inline-flex items-center gap-2"><CheckCircle2 className="w-4 h-4" />{saveMessage}</span>
          {lastReport && (
            <a href={apiClient.getReportDownloadUrl(lastReport.download_url)} className="inline-flex items-center gap-1 underline text-navy-900">
              <Download className="w-3.5 h-3.5" />Download PDF
            </a>
          )}
        </div>
      )}

      {error && (
        <div className="bg-rose-50 border border-rose-200 rounded-lg px-4 py-3 flex items-start gap-2 text-xs text-rose-800">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" /><span>{error}</span>
        </div>
      )}

      {editing ? (
        <SectionCard title="Edit Sample & Strip Metadata">
          <form onSubmit={handleSave} className="p-5 space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">Sample Status</label>
                <select value={editStatus} onChange={(e) => setEditStatus(e.target.value)} className="w-full px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900">
                  {SAMPLE_STATUS_OPTIONS.map((opt) => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
                </select>
              </div>
              {primaryStrip && (
                <>
                  <div>
                    <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">Strip Variant</label>
                    <input list="roche-variants-edit" value={editVariant} onChange={(e) => setEditVariant(e.target.value)} required className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900" />
                    <datalist id="roche-variants-edit">{ROCHE_STRIP_VARIANTS.map((v) => <option key={v} value={v} />)}</datalist>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">Lot Number</label>
                    <input type="text" value={editLot} onChange={(e) => setEditLot(e.target.value)} required className="w-full px-3 py-2 rounded-md border border-lab-border font-mono text-sm text-navy-900" />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">Expiry Date</label>
                    <input type="date" value={editExpiry} min={getTodayIsoDate()} onChange={(e) => setEditExpiry(e.target.value)} required className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900" />
                  </div>
                </>
              )}
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1">Research Notes</label>
              <textarea rows={3} maxLength={2000} value={editNotes} onChange={(e) => setEditNotes(e.target.value)} className="w-full px-3 py-2 rounded-md border border-lab-border text-sm text-navy-900" />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setEditing(false)} className="px-4 py-2 rounded-md border border-lab-border bg-white text-xs font-medium text-slate-700">Cancel</button>
              <button type="submit" disabled={saving} className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 text-white text-xs font-medium disabled:opacity-60">
                <Save className="w-3.5 h-3.5" />{saving ? 'Saving…' : 'Save Changes'}
              </button>
            </div>
          </form>
        </SectionCard>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <SectionCard
            className="lg:col-span-2"
            title="Final Decision & Verification Gate"
            subtitle="Deterministic quality-gated decision & calibration eligibility safeguards"
            action={
              <button type="button" onClick={handleEvaluateDecision} disabled={evaluating} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-xs font-medium disabled:opacity-60">
                <ShieldAlert className="w-3.5 h-3.5" />
                {evaluating ? 'Evaluating…' : 'Evaluate Decision'}
              </button>
            }
          >
            {!decision ? (
              <div className="p-5 text-xs text-slate-500">Click <strong className="text-navy-900">Evaluate Decision</strong> to verify image quality, pad detection, baseline availability, predictions, analyser agreement, and calibration eligibility.</div>
            ) : (
              <div className="p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <StatusBadge label={decision.decision_status} tone={decision.decision_status === 'READY_FOR_PROFESSIONAL_REVIEW' ? 'teal' : decision.decision_status === 'INVALID_ANALYSIS' ? 'rose' : 'amber'} />
                  <div className="flex flex-wrap gap-3 text-[11px] font-mono text-slate-500">
                    <span>model: <strong className="text-navy-900">{decision.model_version}</strong></span>
                    <span>ref: <strong className="text-navy-900">{decision.reference_comparison_status}</strong></span>
                    <span>baseline: <strong className="text-navy-900">{decision.baseline_available ? 'Yes' : 'No'}</strong></span>
                  </div>
                </div>
                <div className="bg-navy-50 border border-navy-100 rounded-md p-3 text-xs text-navy-900"><span className="font-semibold">Next Action:</span> {decision.required_next_action}</div>
                {decision.failed_checks?.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">{decision.failed_checks.map((fc) => <StatusBadge key={fc} label={fc} tone="rose" dot={false} />)}</div>
                )}
                <div className="border-t border-slate-100 pt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
                  <span>Calibration eligible: <strong className={decision.calibration_eligibility?.eligible_for_future_calibration ? 'text-teal-700' : 'text-amber-800'}>{decision.calibration_eligibility?.eligible_for_future_calibration ? 'Yes' : 'No'}</strong></span>
                  <span className="font-mono text-slate-500">auto_retrain: {String(decision.calibration_eligibility?.auto_retrain_permitted ?? false)} · researcher_approved: {String(decision.calibration_eligibility?.researcher_approved ?? false)}</span>
                </div>
              </div>
            )}
          </SectionCard>

          <SectionCard title="1. Sample Information" subtitle="Coded de-identified sample record">
            <dl className="divide-y divide-slate-100 text-sm">
              <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Sample ID</dt><dd className="font-mono font-semibold text-navy-900">{sample.sample_id}</dd></div>
              <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Status</dt><dd><SampleStatusBadge status={sample.sample_status} /></dd></div>
              <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Created</dt><dd className="font-mono text-xs">{new Date(sample.created_at).toLocaleString()}</dd></div>
              <div className="px-5 py-3"><dt className="text-slate-500 mb-1">Research Notes</dt><dd className="text-xs text-slate-700">{sample.research_notes || 'No research notes recorded.'}</dd></div>
            </dl>
          </SectionCard>

          <SectionCard title="Reagent Strip Metadata" subtitle="Linked Roche strip record">
            {primaryStrip ? (
              <dl className="divide-y divide-slate-100 text-sm">
                <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Strip ID</dt><dd className="font-mono text-xs text-navy-900">{primaryStrip.strip_id}</dd></div>
                <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Brand</dt><dd className="font-medium text-navy-900">{primaryStrip.brand}</dd></div>
                <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Variant</dt><dd>{primaryStrip.strip_variant}</dd></div>
                <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Lot Number</dt><dd className="font-mono text-xs">{primaryStrip.lot_number}</dd></div>
                <div className="px-5 py-3 flex justify-between"><dt className="text-slate-500">Expiry Date</dt><dd className="font-mono text-xs">{primaryStrip.expiry_date}</dd></div>
              </dl>
            ) : <EmptyState icon={TestTube2} title="No strip record linked" description="No reagent strip metadata found." />}
          </SectionCard>
        </div>
      )}

      <SectionCard>
        <div className="border-b border-lab-border px-4 overflow-x-auto">
          <div className="flex gap-1 min-w-max">
            {DETAIL_TABS.map((tab) => {
              const Icon = tab.icon
              const active = activeTab === tab.id
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-3 text-xs font-medium border-b-2 ${active ? 'border-teal-600 text-navy-900' : 'border-transparent text-slate-500 hover:text-navy-800'}`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{tab.label}</span>
                  <span className="px-1.5 py-0.5 rounded-full bg-slate-100 text-[10px] font-mono text-slate-600">{tabCounts[tab.id]}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div>
          {activeTab === 'images' && (
            <ImageHistoryPanel
              imagesData={imagesData}
              onDeleteImage={handleDeleteImage}
              emptyAction={onAcquireImages ? <button type="button" onClick={() => onAcquireImages(sample.sample_id)} className="px-4 py-2 rounded-md bg-teal-600 text-white text-xs font-medium">Capture / Upload Images</button> : null}
            />
          )}

          {activeTab === 'vision' && (
            visionResults.length === 0 ? (
              <EmptyState icon={ScanLine} title="No vision analysis results yet" description="Run Image Analysis on an attached baseline or reacted image to inspect quality flags and YOLOv8 pad detection." />
            ) : (
              <div className="p-5 space-y-4">
                {visionResults.map((vis) => (
                  <div key={vis.image_id} className="border border-lab-border rounded-md p-4 space-y-2 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-navy-900">{vis.image_id} ({vis.capture_stage})</span>
                      <div className="flex gap-2">
                        <StatusBadge label={`IQA: ${vis.quality_assessment.quality_status}`} tone={vis.quality_assessment.quality_status === 'pass' ? 'teal' : 'amber'} />
                        <StatusBadge label={`YOLOv8: ${vis.detection.detection_status} (${vis.detection.detected_pad_count}/10)`} tone={vis.detection.detection_status === 'detected_complete' ? 'teal' : 'amber'} />
                      </div>
                    </div>
                    <p className="text-slate-600">{vis.quality_assessment.recommendation}</p>
                    <p className="text-slate-500">Flags: {vis.quality_assessment.quality_flags.length ? vis.quality_assessment.quality_flags.join(', ') : 'None'} · quality_score: null (uncalibrated)</p>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'features' && (
            !featuresData?.items?.length ? (
              <EmptyState icon={Palette} title="No colour features extracted yet" description="Extract border-excluded LAB/HSV colour features from detected pad crops on the Colour Features page." />
            ) : (
              <div className="p-5 space-y-3 text-xs">
                {featuresData.items.map((f) => (
                  <div key={f.image_id} className="border border-lab-border rounded-md p-4 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-mono font-semibold text-navy-900">{f.image_id} ({f.capture_stage})</p>
                      <p className="text-slate-500 mt-0.5">{f.message}</p>
                    </div>
                    <div className="flex gap-2">
                      <StatusBadge label={f.extraction_status} tone={f.extraction_status === 'extracted' ? 'teal' : 'amber'} />
                      <StatusBadge label={`Paired: ${f.paired_pad_count}/${f.pad_count}`} tone="navy" dot={false} />
                    </div>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'results' && (
            <div className="p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-100">
                <div className="flex items-center gap-2">
                  <BrainCircuit className="w-4 h-4 text-navy-800" />
                  <span className="text-xs font-semibold text-navy-900">XGBoost Prediction Engine</span>
                  {prediction && <StatusBadge label={prediction.prediction_status} tone={prediction.prediction_status === 'COMPLETED' ? 'teal' : 'amber'} />}
                </div>
                <button type="button" onClick={handleRunPrediction} disabled={predicting} className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-navy-800 text-white text-xs font-medium disabled:opacity-60">
                  <Play className="w-3.5 h-3.5" />{predicting ? 'Running…' : 'Run Prediction'}
                </button>
              </div>
              {prediction ? (
                <div className="space-y-3">
                  <p className="font-mono text-xs text-slate-600">model_version: <strong className="text-navy-900">{prediction.model_version}</strong> · source_image: <strong className="text-navy-900">{prediction.source_image_id || 'none'}</strong></p>
                  {prediction.warnings?.length > 0 && (
                    <div className="bg-amber-50 border border-amber-200 rounded-md p-3 text-xs text-amber-900 space-y-1">
                      <div className="flex items-center gap-1.5 font-semibold"><AlertTriangle className="w-4 h-4" />Warnings</div>
                      <ul className="list-disc pl-5">{prediction.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
                    </div>
                  )}
                  {prediction.parameters?.length > 0 && (
                    <div className="overflow-x-auto border border-slate-200 rounded-md">
                      <table className="w-full text-xs">
                        <thead><tr><th className="lab-table-head px-3 py-2">Pad</th><th className="lab-table-head px-3 py-2">Parameter</th><th className="lab-table-head px-3 py-2">Predicted</th><th className="lab-table-head px-3 py-2 text-right">Confidence</th><th className="lab-table-head px-3 py-2">Status</th></tr></thead>
                        <tbody>
                          {prediction.parameters.map((p) => (
                            <tr key={`${p.pad_index}-${p.parameter_name}`}>
                              <td className="lab-table-cell font-mono">P{String(p.pad_index).padStart(2, '0')}</td>
                              <td className="lab-table-cell font-medium">{p.parameter_name}</td>
                              <td className="lab-table-cell">{p.predicted_category || '—'}</td>
                              <td className="lab-table-cell font-mono text-right">{p.confidence_is_calibrated && p.confidence !== null ? `${(p.confidence * 100).toFixed(1)}%` : 'null (uncalibrated)'}</td>
                              <td className="lab-table-cell"><StatusBadge label={p.prediction_status} tone={p.prediction_status === 'PREDICTED' ? 'teal' : 'amber'} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ) : <EmptyState icon={TestTube2} title="No predictions executed" description="Click Run Prediction to invoke the configured XGBoost model or verify MODEL_NOT_CONFIGURED status." />}
            </div>
          )}

          {activeTab === 'analyser' && (
            !analyserData?.items?.length ? (
              <EmptyState icon={FileSpreadsheet} title="No analyser reference values imported" description="Import CSV or enter authorised manual reference readings on the Analyser Comparison page." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead><tr><th className="lab-table-head px-4 py-2.5">Ref ID</th><th className="lab-table-head px-4 py-2.5">Model</th><th className="lab-table-head px-4 py-2.5">Parameter</th><th className="lab-table-head px-4 py-2.5">Result</th><th className="lab-table-head px-4 py-2.5">Unit / Category</th><th className="lab-table-head px-4 py-2.5">Source</th></tr></thead>
                  <tbody>
                    {analyserData.items.map((a) => (
                      <tr key={a.reference_id}>
                        <td className="lab-table-cell font-mono text-xs text-slate-500">{a.reference_id}</td>
                        <td className="lab-table-cell text-xs">{a.analyser_model}</td>
                        <td className="lab-table-cell font-medium text-xs">{a.parameter_name}</td>
                        <td className="lab-table-cell font-mono text-xs">{a.reference_result}</td>
                        <td className="lab-table-cell text-xs">{a.reference_unit_or_category}</td>
                        <td className="lab-table-cell"><StatusBadge label={a.source_type} tone="navy" dot={false} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {activeTab === 'validation' && (
            !validationData?.records?.length ? (
              <EmptyState icon={GitCompareArrows} title="No validation comparisons recorded" description="Run comparison from the Analyser Comparison page to inspect agreements and discrepancies." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead><tr><th className="lab-table-head px-4 py-2.5">Parameter</th><th className="lab-table-head px-4 py-2.5">AI</th><th className="lab-table-head px-4 py-2.5">Analyser</th><th className="lab-table-head px-4 py-2.5">Status</th><th className="lab-table-head px-4 py-2.5">Notes</th></tr></thead>
                  <tbody>
                    {validationData.records.map((v) => (
                      <tr key={v.validation_id}>
                        <td className="lab-table-cell font-medium text-xs">{v.parameter_name}</td>
                        <td className="lab-table-cell text-xs">{v.ai_value ?? '—'}</td>
                        <td className="lab-table-cell text-xs">{v.analyser_value ?? '—'}</td>
                        <td className="lab-table-cell"><StatusBadge label={v.agreement_status} tone={v.agreement_status === 'AGREEMENT' ? 'teal' : v.agreement_status === 'DISCREPANCY' ? 'rose' : 'amber'} /></td>
                        <td className="lab-table-cell text-xs text-slate-600">{v.comparison_notes || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {activeTab === 'quality' && (
            !sample.quality_events?.length ? (
              <EmptyState icon={ShieldAlert} title="No quality events flagged" description="Image quality review flags and decision gate warnings appear here." />
            ) : (
              <div className="divide-y divide-slate-100">
                {sample.quality_events.map((ev) => (
                  <div key={ev.event_id} className="px-5 py-3 text-xs flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="font-semibold text-navy-900">{ev.event_type}</p>
                      <p className="text-slate-600 mt-0.5">{ev.description}</p>
                    </div>
                    <span className="font-mono text-[11px] text-slate-400">{new Date(ev.created_at).toLocaleString()}</span>
                  </div>
                ))}
              </div>
            )
          )}

          {activeTab === 'audit' && (
            <div className="space-y-4">
              <form onSubmit={handleRecordReview} className="p-4 bg-slate-50 border-b border-slate-100 grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-600 mb-1">Reviewer ID/Role</label>
                  <input type="text" required value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="e.g. lab_reviewer_01" className="w-full px-2.5 py-1.5 rounded border border-lab-border bg-white text-xs" />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-600 mb-1">Outcome</label>
                  <select value={reviewOutcome} onChange={(e) => setReviewOutcome(e.target.value)} className="w-full px-2.5 py-1.5 rounded border border-lab-border bg-white text-xs">
                    <option value="verified">verified</option>
                    <option value="recapture_requested">recapture_requested</option>
                    <option value="discrepancy_noted">discrepancy_noted</option>
                    <option value="rejected">rejected</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-semibold uppercase text-slate-600 mb-1">Review Notes</label>
                  <input type="text" required value={reviewNotes} onChange={(e) => setReviewNotes(e.target.value)} placeholder="Professional review observation" className="w-full px-2.5 py-1.5 rounded border border-lab-border bg-white text-xs" />
                </div>
                <button type="submit" disabled={submittingReview} className="px-3 py-1.5 rounded-md bg-navy-800 text-white text-xs font-medium disabled:opacity-60">
                  {submittingReview ? 'Recording…' : 'Record Manual Review'}
                </button>
              </form>

              {!sample.audit_logs?.length ? (
                <EmptyState icon={Activity} title="No audit entries found" description="Actions for this sample appear here chronologically (append-only)." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse">
                    <thead><tr><th className="lab-table-head px-4 py-2">Timestamp</th><th className="lab-table-head px-4 py-2">Action</th><th className="lab-table-head px-4 py-2">Actor</th><th className="lab-table-head px-4 py-2">Details</th></tr></thead>
                    <tbody>
                      {sample.audit_logs.map((entry) => (
                        <tr key={entry.id}>
                          <td className="lab-table-cell font-mono text-[11px] whitespace-nowrap">{new Date(entry.created_at).toLocaleString()}</td>
                          <td className="lab-table-cell font-medium text-xs text-navy-900">{entry.action}</td>
                          <td className="lab-table-cell text-xs">{entry.actor}</td>
                          <td className="lab-table-cell text-xs text-slate-600">{entry.details || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      </SectionCard>

      {confirmDelete && (
        <div className="fixed inset-0 z-50 bg-navy-950/50 flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="bg-white border border-lab-border rounded-lg shadow-lg max-w-md w-full p-6 space-y-4">
            <h3 className="text-base font-semibold text-navy-900">Delete Sample {sample.sample_id}?</h3>
            <p className="text-sm text-slate-600 leading-relaxed">This permanently deletes the sample and cascaded records while keeping the deletion audit entry.</p>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setConfirmDelete(false)} disabled={deleting} className="px-3.5 py-2 rounded-md border border-lab-border bg-white text-xs font-medium text-slate-700">Cancel</button>
              <button type="button" onClick={handleDelete} disabled={deleting} className="px-3.5 py-2 rounded-md bg-rose-600 hover:bg-rose-700 text-white text-xs font-medium disabled:opacity-60">{deleting ? 'Deleting…' : 'Confirm Delete'}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
