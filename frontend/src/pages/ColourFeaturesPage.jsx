import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  FlaskConical,
  Info,
  Palette,
  Play,
  ShieldAlert,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { apiClient } from '../services/api'

const COMPARISON_BADGE = {
  paired_with_baseline: { label: 'Paired', tone: 'teal' },
  is_baseline_reference: { label: 'Baseline Ref', tone: 'navy' },
  baseline_unavailable: { label: 'Baseline Unavailable', tone: 'amber' },
  pad_mismatch: { label: 'Pad Mismatch', tone: 'rose' },
}

export function ColourFeaturesPage({ onGoToAnalysis, onDataChanged }) {
  const [samples, setSamples] = useState([])
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [images, setImages] = useState([])
  const [selectedImageId, setSelectedImageId] = useState('')
  const [sampleFeatures, setSampleFeatures] = useState(null)

  const [loadingSamples, setLoadingSamples] = useState(true)
  const [loadingFeatures, setLoadingFeatures] = useState(false)
  const [extracting, setExtracting] = useState(false)
  const [error, setError] = useState(null)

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

  const loadSampleContext = useCallback(async (sampleId) => {
    if (!sampleId) {
      setImages([])
      setSelectedImageId('')
      setSampleFeatures(null)
      return
    }
    setLoadingFeatures(true)
    setError(null)
    try {
      const [imgData, featData] = await Promise.all([
        apiClient.getSampleImages(sampleId),
        apiClient.getSampleFeatures(sampleId),
      ])
      const imgList = imgData.items || []
      setImages(imgList)
      setSelectedImageId((prev) => (prev && imgList.some((i) => i.image_id === prev) ? prev : imgList[0]?.image_id || ''))
      setSampleFeatures(featData)
    } catch (err) {
      setError(err.message || 'Unable to load sample images or features.')
    } finally {
      setLoadingFeatures(false)
    }
  }, [])

  useEffect(() => {
    loadSampleContext(selectedSampleId)
  }, [selectedSampleId, loadSampleContext])

  const handleExtract = async () => {
    if (!selectedImageId || extracting) return
    setExtracting(true)
    setError(null)
    try {
      await apiClient.extractFeatures(selectedImageId)
      await loadSampleContext(selectedSampleId)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Feature extraction failed.')
    } finally {
      setExtracting(false)
    }
  }

  const activeFeatureSet =
    sampleFeatures?.items?.find((item) => item.image_id === selectedImageId) || null
  const padFeatures = activeFeatureSet?.pad_features || []
  const selectedImage = images.find((img) => img.image_id === selectedImageId) || null

  return (
    <div className="space-y-6">
      <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <p className="text-xs text-amber-900 leading-relaxed">
          <strong className="uppercase tracking-wide">Physical Colour Features Only:</strong>{' '}
          Feature extraction runs independently of any prediction model using border-excluded robust
          medians and dispersion (IQR/MAD) in CIE L*a*b* and circular HSV. Colour differences do not
          represent clinical thresholds or medical diagnoses.
        </p>
      </div>

      {error && <ErrorBanner title="Colour Feature Extraction Issue" message={error} onRetry={loadSamples} />}

      {loadingSamples ? (
        <div className="lab-card py-12 text-center text-sm text-slate-500">Loading samples…</div>
      ) : samples.length === 0 ? (
        <SectionCard title="Select Sample & Strip Image">
          <EmptyState
            icon={FlaskConical}
            title="No registered samples available"
            description="Register a sample, acquire baseline/reacted images, and run Vision Analysis before extracting pad-level colour features."
            footer={
              <button
                type="button"
                onClick={onGoToAnalysis}
                className="px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium"
              >
                Go to Image Analysis
              </button>
            }
          />
        </SectionCard>
      ) : (
        <SectionCard
          title="Extract Pad-Level Colour Features"
          subtitle="Matches reacted pads strictly against baseline features from the same sample and strip"
          action={
            <button
              type="button"
              onClick={handleExtract}
              disabled={!selectedImageId || extracting}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              {extracting ? 'Extracting…' : activeFeatureSet ? 'Re-extract Features' : 'Extract Features'}
            </button>
          }
        >
          <div className="p-5 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5">
                Sample ID
              </label>
              <select
                value={selectedSampleId}
                onChange={(e) => setSelectedSampleId(e.target.value)}
                className="w-full px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-sm text-navy-900"
              >
                {samples.map((s) => (
                  <option key={s.sample_id} value={s.sample_id}>
                    {s.sample_id} ({s.sample_status})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5">
                Strip Image
              </label>
              <select
                value={selectedImageId}
                onChange={(e) => setSelectedImageId(e.target.value)}
                disabled={images.length === 0}
                className="w-full px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-xs text-navy-900 disabled:bg-slate-50"
              >
                {images.length === 0 ? (
                  <option value="">No images for this sample</option>
                ) : (
                  images.map((img) => (
                    <option key={img.image_id} value={img.image_id}>
                      {img.image_id} · {img.capture_stage.toUpperCase()} · {img.strip_id}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>
        </SectionCard>
      )}

      {selectedImage && (
        <SectionCard
          title="Original Strip Image"
          subtitle={`${selectedImage.sample_id} · ${selectedImage.strip_id} · ${selectedImage.capture_stage}`}
          action={
            activeFeatureSet ? (
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  label={activeFeatureSet.extraction_status}
                  tone={activeFeatureSet.extraction_status === 'extracted' ? 'teal' : 'amber'}
                />
                <StatusBadge label={activeFeatureSet.processing_version} tone="navy" dot={false} />
              </div>
            ) : null
          }
        >
          <div className="p-5 flex flex-col lg:flex-row items-center gap-5">
            <img
              src={apiClient.getImageFileUrl(selectedImage.file_url)}
              alt="Original strip"
              className="max-h-52 rounded border border-slate-200 object-contain bg-navy-950/5"
            />
            <div className="flex-1 text-xs text-slate-600 space-y-2">
              {loadingFeatures ? (
                <p>Loading extracted feature history…</p>
              ) : !activeFeatureSet ? (
                <div className="flex items-start gap-2 text-slate-600">
                  <Info className="w-4 h-4 text-teal-600 shrink-0 mt-0.5" />
                  <span>
                    No colour features extracted for this image yet. Run{' '}
                    <strong className="text-navy-900">Vision Analysis</strong> first (so pad crops
                    exist), then click <strong className="text-navy-900">Extract Features</strong>.
                  </span>
                </div>
              ) : activeFeatureSet.extraction_status === 'no_detected_pads' ? (
                <div className="bg-amber-50 border border-amber-200 rounded-md p-3.5 flex items-start gap-2.5 text-amber-900">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-700" />
                  <span>{activeFeatureSet.message}</span>
                </div>
              ) : (
                <div className="space-y-1.5">
                  <p className="font-medium text-navy-900">{activeFeatureSet.message}</p>
                  <p>
                    Baseline available:{' '}
                    <span className="font-mono font-semibold text-navy-900">
                      {activeFeatureSet.baseline_available ? 'Yes' : 'No'}
                    </span>
                    {activeFeatureSet.baseline_image_id && (
                      <span className="ml-1.5 font-mono text-slate-500">
                        ({activeFeatureSet.baseline_image_id})
                      </span>
                    )}
                  </p>
                  <p>
                    Paired pads:{' '}
                    <span className="font-mono font-semibold text-navy-900">
                      {activeFeatureSet.paired_pad_count} / {activeFeatureSet.pad_count}
                    </span>
                  </p>
                </div>
              )}
            </div>
          </div>
        </SectionCard>
      )}

      {padFeatures.length > 0 && (
        <>
          <SectionCard
            title={`Detected Pad Crops & Colour Swatches (${padFeatures.length})`}
            subtitle="Border-trimmed interior median colour preview (sRGB approximation of CIE L*a*b*)"
          >
            <div className="p-5 grid grid-cols-2 sm:grid-cols-5 gap-3">
              {padFeatures.map((pf) => {
                const badge = COMPARISON_BADGE[pf.comparison_status] || {
                  label: pf.comparison_status,
                  tone: 'slate',
                }
                return (
                  <div key={pf.pad_index} className="border border-lab-border rounded-md p-2.5 bg-white space-y-2">
                    <img
                      src={apiClient.getImageFileUrl(pf.crop_url)}
                      alt={`Pad ${pf.pad_index}`}
                      className="w-full h-14 object-contain bg-slate-50 rounded"
                    />
                    <div className="flex items-center justify-center gap-1.5">
                      {pf.baseline_hex_preview && (
                        <span
                          className="w-4 h-4 rounded border border-slate-300"
                          style={{ backgroundColor: pf.baseline_hex_preview }}
                          title={`Baseline: ${pf.baseline_hex_preview}`}
                        />
                      )}
                      <span
                        className="w-4 h-4 rounded border border-slate-300"
                        style={{ backgroundColor: pf.hex_preview }}
                        title={`Sample: ${pf.hex_preview}`}
                      />
                    </div>
                    <div className="text-center">
                      <p className="font-mono text-[11px] font-semibold text-navy-900">
                        Pad {String(pf.pad_index).padStart(2, '0')}
                      </p>
                      <div className="mt-1 flex justify-center">
                        <StatusBadge label={badge.label} tone={badge.tone} dot={false} />
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </SectionCard>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <SectionCard
              title="CIE L*a*b* Robust Colour Features"
              subtitle="Border-excluded interior medians with IQR, MAD, and std dispersion"
            >
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead>
                    <tr>
                      <th className="lab-table-head px-3 py-2">Pad</th>
                      <th className="lab-table-head px-3 py-2 text-right">Med L*</th>
                      <th className="lab-table-head px-3 py-2 text-right">Med a*</th>
                      <th className="lab-table-head px-3 py-2 text-right">Med b*</th>
                      <th className="lab-table-head px-3 py-2 text-right">IQR (L/a/b)</th>
                      <th className="lab-table-head px-3 py-2 text-right">MAD (L/a/b)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {padFeatures.map((pf) => (
                      <tr key={pf.pad_index}>
                        <td className="lab-table-cell font-mono text-xs font-semibold text-navy-900">
                          P{String(pf.pad_index).padStart(2, '0')}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {pf.lab_features.median_l.toFixed(2)}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {pf.lab_features.median_a.toFixed(2)}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {pf.lab_features.median_b.toFixed(2)}
                        </td>
                        <td className="lab-table-cell font-mono text-[11px] text-right text-slate-500">
                          {pf.lab_features.iqr_l.toFixed(1)}/{pf.lab_features.iqr_a.toFixed(1)}/{pf.lab_features.iqr_b.toFixed(1)}
                        </td>
                        <td className="lab-table-cell font-mono text-[11px] text-right text-slate-500">
                          {pf.lab_features.mad_l.toFixed(1)}/{pf.lab_features.mad_a.toFixed(1)}/{pf.lab_features.mad_b.toFixed(1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </SectionCard>

            <SectionCard
              title="HSV Robust Colour Features"
              subtitle="Circular Hue median & MAD (degrees), S and V in 0–100%"
            >
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead>
                    <tr>
                      <th className="lab-table-head px-3 py-2">Pad</th>
                      <th className="lab-table-head px-3 py-2 text-right">Med H°</th>
                      <th className="lab-table-head px-3 py-2 text-right">Med S%</th>
                      <th className="lab-table-head px-3 py-2 text-right">Med V%</th>
                      <th className="lab-table-head px-3 py-2 text-right">Circ MAD H</th>
                      <th className="lab-table-head px-3 py-2 text-right">IQR (S/V)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {padFeatures.map((pf) => (
                      <tr key={pf.pad_index}>
                        <td className="lab-table-cell font-mono text-xs font-semibold text-navy-900">
                          P{String(pf.pad_index).padStart(2, '0')}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {pf.hsv_features.median_h.toFixed(1)}°
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {pf.hsv_features.median_s.toFixed(1)}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {pf.hsv_features.median_v.toFixed(1)}
                        </td>
                        <td className="lab-table-cell font-mono text-[11px] text-right text-slate-500">
                          {pf.hsv_features.circular_mad_h.toFixed(1)}°
                        </td>
                        <td className="lab-table-cell font-mono text-[11px] text-right text-slate-500">
                          {pf.hsv_features.iqr_s.toFixed(1)}/{pf.hsv_features.iqr_v.toFixed(1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </SectionCard>
          </div>

          <SectionCard
            title="Baseline vs Reacted Colour Comparison"
            subtitle="ΔL* = L_reacted - L_baseline, Δa*, Δb*, CIE76 ΔE76, and CIEDE2000 ΔE00 (same strip & pad index only)"
          >
            <div className="overflow-x-auto">
              <table className="w-full border-collapse">
                <thead>
                  <tr>
                    <th className="lab-table-head px-3 py-2">Pad</th>
                    <th className="lab-table-head px-3 py-2">Swatches</th>
                    <th className="lab-table-head px-3 py-2">Status</th>
                    <th className="lab-table-head px-3 py-2 text-right">ΔL*</th>
                    <th className="lab-table-head px-3 py-2 text-right">Δa*</th>
                    <th className="lab-table-head px-3 py-2 text-right">Δb*</th>
                    <th className="lab-table-head px-3 py-2 text-right">ΔE76</th>
                    <th className="lab-table-head px-3 py-2 text-right">ΔE00</th>
                    <th className="lab-table-head px-3 py-2 text-right">ΔH°</th>
                  </tr>
                </thead>
                <tbody>
                  {padFeatures.map((pf) => {
                    const diff = pf.color_difference
                    const badge = COMPARISON_BADGE[pf.comparison_status] || {
                      label: pf.comparison_status,
                      tone: 'slate',
                    }
                    return (
                      <tr key={pf.pad_index}>
                        <td className="lab-table-cell font-mono text-xs font-semibold text-navy-900">
                          P{String(pf.pad_index).padStart(2, '0')}
                        </td>
                        <td className="lab-table-cell">
                          <div className="flex items-center gap-1.5">
                            {pf.baseline_hex_preview ? (
                              <span
                                className="w-4 h-4 rounded border border-slate-300"
                                style={{ backgroundColor: pf.baseline_hex_preview }}
                              />
                            ) : (
                              <span className="text-[10px] text-slate-400">—</span>
                            )}
                            <span className="text-[10px] text-slate-400">→</span>
                            <span
                              className="w-4 h-4 rounded border border-slate-300"
                              style={{ backgroundColor: pf.hex_preview }}
                            />
                          </div>
                        </td>
                        <td className="lab-table-cell">
                          <StatusBadge label={badge.label} tone={badge.tone} />
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {diff ? diff.delta_l.toFixed(2) : '—'}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {diff ? diff.delta_a.toFixed(2) : '—'}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {diff ? diff.delta_b.toFixed(2) : '—'}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right font-semibold text-navy-900">
                          {diff ? diff.delta_e_76.toFixed(2) : '—'}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right font-semibold text-teal-700">
                          {diff ? diff.delta_e_2000.toFixed(2) : '—'}
                        </td>
                        <td className="lab-table-cell font-mono text-xs text-right">
                          {diff ? `${diff.delta_h.toFixed(1)}°` : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </SectionCard>
        </>
      )}

      {!padFeatures.length && activeFeatureSet && activeFeatureSet.extraction_status !== 'no_detected_pads' && (
        <EmptyState
          icon={Palette}
          title="No pad feature rows recorded"
          description="Run Vision Analysis with a configured YOLOv8 model to extract pad crops before colour feature extraction."
        />
      )}
    </div>
  )
}
