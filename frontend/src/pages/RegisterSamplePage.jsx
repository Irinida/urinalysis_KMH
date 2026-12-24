import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  FlaskConical,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { SampleStatusBadge } from '../components/common/SampleStatusBadge'
import { SectionCard } from '../components/common/SectionCard'
import { ROCHE_STRIP_VARIANTS, getTodayIsoDate } from '../constants/samples'
import { apiClient } from '../services/api'

const CUSTOM_VARIANT_OPTION = 'Other Roche 10-Pad Variant'

export function RegisterSamplePage({ onSampleCreated, onViewSample, onGoToRecords }) {
  const [sampleId, setSampleId] = useState('')
  const [loadingId, setLoadingId] = useState(true)
  const [stripVariant, setStripVariant] = useState(ROCHE_STRIP_VARIANTS[0])
  const [customVariant, setCustomVariant] = useState('')
  const [lotNumber, setLotNumber] = useState('')
  const [expiryDate, setExpiryDate] = useState('')
  const [researchNotes, setResearchNotes] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [createdSample, setCreatedSample] = useState(null)

  const todayIso = getTodayIsoDate()

  const fetchNextId = useCallback(async () => {
    setLoadingId(true)
    try {
      const data = await apiClient.getNextSampleId()
      setSampleId(data.sample_id)
    } catch (err) {
      setError(err.message || 'Unable to generate next Sample ID. Ensure the backend is running.')
    } finally {
      setLoadingId(false)
    }
  }, [])

  useEffect(() => {
    fetchNextId()
  }, [fetchNextId])

  const effectiveVariant =
    stripVariant === CUSTOM_VARIANT_OPTION ? customVariant.trim() : stripVariant

  const validateForm = () => {
    if (!effectiveVariant) {
      return 'Please select or enter a Roche strip variant.'
    }
    const cleanedLot = lotNumber.trim()
    if (cleanedLot.length < 2) {
      return 'Lot number must be at least 2 characters.'
    }
    if (!expiryDate) {
      return 'Expiry date is required.'
    }
    if (expiryDate < todayIso) {
      return 'Expiry date cannot be in the past.'
    }
    return null
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (submitting) return

    const validationError = validateForm()
    if (validationError) {
      setError(validationError)
      return
    }

    setSubmitting(true)
    setError(null)
    try {
      const payload = {
        sample_id: sampleId || undefined,
        research_notes: researchNotes.trim() || null,
        strip: {
          brand: 'Roche',
          strip_variant: effectiveVariant,
          lot_number: lotNumber.trim(),
          expiry_date: expiryDate,
        },
      }
      const created = await apiClient.createSample(payload)
      setCreatedSample(created)
      onSampleCreated?.(created)
    } catch (err) {
      setError(err.message || 'Failed to register sample.')
      if (err.status === 409) {
        fetchNextId()
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleRegisterAnother = () => {
    setCreatedSample(null)
    setLotNumber('')
    setExpiryDate('')
    setCustomVariant('')
    setStripVariant(ROCHE_STRIP_VARIANTS[0])
    setResearchNotes('')
    setError(null)
    fetchNextId()
  }

  if (createdSample) {
    const strip = createdSample.strips?.[0]
    return (
      <div className="max-w-2xl space-y-5">
        <div className="lab-card p-6 border-l-4 border-l-teal-600 space-y-5">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-full bg-teal-50 text-teal-700 flex items-center justify-center shrink-0">
              <CheckCircle2 className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-navy-900">
                Sample Registered Successfully
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Stored offline in SQLite along with its Roche strip metadata and audit log entry.
              </p>
            </div>
          </div>

          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-4 bg-slate-50 border border-slate-200 rounded-md p-4 text-sm">
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Coded Sample ID
              </dt>
              <dd className="mt-1 font-mono font-semibold text-navy-900">
                {createdSample.sample_id}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Status
              </dt>
              <dd className="mt-1">
                <SampleStatusBadge status={createdSample.sample_status} />
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Reagent Strip
              </dt>
              <dd className="mt-1 text-navy-900">
                {strip ? `${strip.brand} — ${strip.strip_variant}` : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Lot / Expiry
              </dt>
              <dd className="mt-1 font-mono text-xs text-navy-900">
                {strip ? `${strip.lot_number} · Exp ${strip.expiry_date}` : '—'}
              </dd>
            </div>
          </dl>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <button
              type="button"
              onClick={() => onViewSample?.(createdSample.sample_id)}
              className="px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-sm font-medium transition-colors"
            >
              View Sample Detail
            </button>
            <button
              type="button"
              onClick={handleRegisterAnother}
              className="px-4 py-2 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-sm font-medium transition-colors"
            >
              Register Another Sample
            </button>
            <button
              type="button"
              onClick={onGoToRecords}
              className="px-4 py-2 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-navy-800 text-sm font-medium transition-colors"
            >
              Browse Sample Records
            </button>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-3xl space-y-5">
      <div className="bg-navy-50 border border-navy-100 rounded-lg px-4 py-3 flex items-start gap-3">
        <ShieldCheck className="w-5 h-5 text-teal-700 shrink-0 mt-0.5" />
        <div>
          <p className="text-xs font-semibold text-navy-900 uppercase tracking-wide">
            De-Identified Research Intake
          </p>
          <p className="text-xs text-slate-600 mt-0.5 leading-relaxed">
            Use only the automatically generated coded sample ID. Do <strong>not</strong> enter
            patient names, phone numbers, addresses, medical record numbers, or other personal
            identifiers.
          </p>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="bg-rose-50 border border-rose-200 rounded-lg px-4 py-3 flex items-start gap-2.5 text-sm text-rose-800"
        >
          <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <SectionCard
        title="Register Coded Urine Sample"
        subtitle="Creates linked SAMPLE and STRIP_RECORD entries inside a single SQLite transaction"
      >
        <form onSubmit={handleSubmit} className="p-6 space-y-6">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div>
              <label
                htmlFor="sample-id"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
              >
                Sample ID (Auto-generated)
              </label>
              <div className="flex gap-2">
                <input
                  id="sample-id"
                  type="text"
                  value={loadingId ? 'Generating…' : sampleId}
                  readOnly
                  className="flex-1 px-3 py-2 rounded-md border border-lab-border bg-slate-50 font-mono text-sm font-semibold text-navy-900 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={fetchNextId}
                  disabled={loadingId || submitting}
                  className="px-2.5 py-2 rounded-md border border-lab-border bg-white text-slate-600 hover:bg-slate-50 hover:text-navy-900 disabled:opacity-50 transition-colors"
                  title="Refresh auto-generated sample ID"
                >
                  <RefreshCw className={`w-4 h-4 ${loadingId ? 'animate-spin' : ''}`} />
                </button>
              </div>
              <p className="mt-1 text-[11px] text-slate-500">
                Guaranteed unique coded identifier on save.
              </p>
            </div>

            <div>
              <label
                htmlFor="strip-brand"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
              >
                Strip Brand
              </label>
              <input
                id="strip-brand"
                type="text"
                value="Roche"
                readOnly
                className="w-full px-3 py-2 rounded-md border border-lab-border bg-slate-50 text-sm font-medium text-navy-900 focus:outline-none"
              />
              <p className="mt-1 text-[11px] text-slate-500">
                Standardized to Roche reagent strips for this research protocol.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div>
              <label
                htmlFor="strip-variant"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
              >
                Strip Variant <span className="text-rose-600">*</span>
              </label>
              <select
                id="strip-variant"
                value={stripVariant}
                onChange={(e) => setStripVariant(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600"
              >
                {ROCHE_STRIP_VARIANTS.map((variant) => (
                  <option key={variant} value={variant}>
                    {variant}
                  </option>
                ))}
              </select>
            </div>

            {stripVariant === CUSTOM_VARIANT_OPTION && (
              <div>
                <label
                  htmlFor="custom-variant"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
                >
                  Specify Variant <span className="text-rose-600">*</span>
                </label>
                <input
                  id="custom-variant"
                  type="text"
                  value={customVariant}
                  onChange={(e) => setCustomVariant(e.target.value)}
                  placeholder="e.g. Combur 10 Test M (batch)"
                  maxLength={120}
                  required
                  className="w-full px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600"
                />
              </div>
            )}

            <div>
              <label
                htmlFor="lot-number"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
              >
                Lot Number <span className="text-rose-600">*</span>
              </label>
              <input
                id="lot-number"
                type="text"
                value={lotNumber}
                onChange={(e) => setLotNumber(e.target.value)}
                placeholder="e.g. LOT-784512"
                maxLength={64}
                required
                className="w-full px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600"
              />
            </div>

            <div>
              <label
                htmlFor="expiry-date"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
              >
                Expiry Date <span className="text-rose-600">*</span>
              </label>
              <input
                id="expiry-date"
                type="date"
                value={expiryDate}
                min={todayIso}
                onChange={(e) => setExpiryDate(e.target.value)}
                required
                className="w-full px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label
                htmlFor="research-notes"
                className="block text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Research Notes (Optional)
              </label>
              <span className="text-[11px] font-mono text-slate-400">
                {researchNotes.length}/2000
              </span>
            </div>
            <textarea
              id="research-notes"
              rows={3}
              maxLength={2000}
              value={researchNotes}
              onChange={(e) => setResearchNotes(e.target.value)}
              placeholder="Optional lab context (e.g., lighting conditions, ambient temperature, protocol batch). No patient identifiers."
              className="w-full px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600 resize-y"
            />
          </div>

          <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={onGoToRecords}
              className="px-4 py-2 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-sm font-medium text-slate-700 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || loadingId || !sampleId}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-sm font-medium disabled:opacity-60 transition-colors"
            >
              <FlaskConical className="w-4 h-4" />
              {submitting ? 'Registering…' : 'Register Sample'}
            </button>
          </div>
        </form>
      </SectionCard>
    </div>
  )
}
