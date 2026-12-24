import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  FlaskConical,
  Info,
  Play,
  ScanLine,
  ShieldAlert,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { apiClient } from '../services/api'

const DETECTION_STATUS_META = {
  detected_complete: { label: '10 Pads Detected', tone: 'teal' },
  incomplete_detection: { label: 'Incomplete Detection', tone: 'amber' },
  unexpected_pad_count: { label: 'Unexpected Count', tone: 'amber' },
  no_pads_detected: { label: 'No Pads Detected', tone: 'amber' },
  model_not_configured: { label: 'Model Not Configured', tone: 'amber' },
  model_load_error: { label: 'Model Load Error', tone: 'rose' },
  inference_error: { label: 'Inference Error', tone: 'rose' },
}

export function ImageAnalysisPage({ onGoToAcquisition, onDataChanged }) {
  const [samples, setSamples] = useState([])
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [images, setImages] = useState([])
  const [selectedImageId, setSelectedImageId] = useState('')
  const [result, setResult] = useState(null)

  const [loadingSamples, setLoadingSamples] = useState(true)
  const [loadingImages, setLoadingImages] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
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

  const loadImages = useCallback(async (sampleId) => {
    if (!sampleId) {
      setImages([])
      setSelectedImageId('')
      return
    }
    setLoadingImages(true)
    try {
      const data = await apiClient.getSampleImages(sampleId)
      const list = data.items || []
      setImages(list)
      setSelectedImageId((prev) => (prev && list.some((i) => i.image_id === prev) ? prev : list[0]?.image_id || ''))
    } catch (err) {
      setError(err.message || 'Unable to load images.')
    } finally {
      setLoadingImages(false)
    }
  }, [])

  useEffect(() => {
    loadImages(selectedSampleId)
  }, [selectedSampleId, loadImages])

  useEffect(() => {
    if (!selectedImageId) {
      setResult(null)
      return
    }
    let cancelled = false
    apiClient
      .getVisionResults(selectedImageId)
      .then((res) => {
        if (!cancelled) setResult(res)
      })
      .catch((err) => {
        if (!cancelled && err.status === 404) {
          setResult(null)
        }
      })
    return () => {
      cancelled = true
    }
  }, [selectedImageId])

  const handleAnalyze = async () => {
    if (!selectedImageId || analyzing) return
    setAnalyzing(true)
    setError(null)
    try {
      const res = await apiClient.analyzeImage(selectedImageId)
      setResult(res)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Vision analysis failed.')
    } finally {
      setAnalyzing(false)
    }
  }

  const selectedImage = images.find((img) => img.image_id === selectedImageId) || null
  const qa = result?.quality_assessment
  const det = result?.detection
  const detMeta = det ? DETECTION_STATUS_META[det.detection_status] || { label: det.detection_status, tone: 'slate' } : null
  const metrics = qa?.metrics || {}
  const stripLoc = metrics.strip_localization || {}

  return (
    <div className="space-y-6">
      <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-900 leading-relaxed">
          <p className="font-semibold uppercase tracking-wide">
            Computer Vision Stage — No Parameter Predictions
          </p>
          <p className="mt-0.5">
            This module performs OpenCV preprocessing, uncalibrated image quality assessment
            (<code className="font-mono">quality_score: null</code>), and YOLOv8 ten-pad detection
            when <code className="font-mono">data/models/best.pt</code> is available. No detections
            are fabricated and no urine parameter results are generated.
          </p>
        </div>
      </div>

      {error && <ErrorBanner title="Vision Pipeline Error" message={error} onRetry={loadSamples} />}

      {loadingSamples ? (
        <div className="lab-card py-12 text-center text-sm text-slate-500">Loading samples…</div>
      ) : samples.length === 0 ? (
        <SectionCard title="Select Image for Vision Analysis">
          <EmptyState
            icon={FlaskConical}
            title="No samples with images available"
            description="Register a sample and acquire a baseline or reacted Roche Combur 10 strip image before running computer vision analysis."
            footer={
              <button
                type="button"
                onClick={onGoToAcquisition}
                className="px-4 py-2 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-xs font-medium"
              >
                Go to Image Acquisition
              </button>
            }
          />
        </SectionCard>
      ) : (
        <SectionCard
          title="OpenCV Quality & Ten-Pad Detection"
          subtitle="Original uploaded image is preserved read-only; analysis runs on a working copy"
          action={
            <button
              type="button"
              onClick={handleAnalyze}
              disabled={!selectedImageId || analyzing}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium disabled:opacity-50 transition-colors"
            >
              <Play className="w-3.5 h-3.5" />
              {analyzing ? 'Analyzing…' : result ? 'Re-run Analysis' : 'Run Vision Analysis'}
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
              {loadingImages ? (
                <div className="px-3 py-2 rounded-md border border-lab-border bg-slate-50 text-xs text-slate-500">
                  Loading images…
                </div>
              ) : images.length === 0 ? (
                <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-md border border-lab-border bg-slate-50 text-xs text-slate-600">
                  <span>No images attached to this sample.</span>
                  <button
                    type="button"
                    onClick={onGoToAcquisition}
                    className="font-medium text-teal-700 hover:underline whitespace-nowrap"
                  >
                    Upload
                  </button>
                </div>
              ) : (
                <select
                  value={selectedImageId}
                  onChange={(e) => setSelectedImageId(e.target.value)}
                  className="w-full px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-xs text-navy-900"
                >
                  {images.map((img) => (
                    <option key={img.image_id} value={img.image_id}>
                      {img.image_id} · {img.capture_stage.toUpperCase()} · {img.metadata?.width}×{img.metadata?.height} ({img.image_status})
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>
        </SectionCard>
      )}

      {selectedImage && !result && !analyzing && (
        <SectionCard title="Selected Image Preview">
          <div className="p-5 flex flex-col md:flex-row items-center gap-5">
            <img
              src={apiClient.getImageFileUrl(selectedImage.file_url)}
              alt="Selected strip"
              className="max-h-56 rounded border border-slate-200 object-contain bg-navy-950/5"
            />
            <div className="text-sm text-slate-600 space-y-2">
              <p className="font-medium text-navy-900">No vision analysis result stored yet.</p>
              <p className="text-xs leading-relaxed">
                Click <span className="font-semibold text-navy-900">Run Vision Analysis</span> to
                execute OpenCV preprocessing, quality assessment, and YOLOv8 ten-pad detection.
              </p>
            </div>
          </div>
        </SectionCard>
      )}

      {result && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <SectionCard
              title="Image Quality Assessment (Module B)"
              subtitle="Configurable uncalibrated engineering defaults — experimental calibration required"
              action={
                <StatusBadge
                  label={qa.quality_status === 'pass' ? 'Pass' : 'Review Recommended'}
                  tone={qa.quality_status === 'pass' ? 'teal' : 'amber'}
                />
              }
            >
              <div className="p-5 space-y-4">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="bg-slate-50 border border-slate-200 rounded-md p-3">
                    <p className="text-slate-500 uppercase tracking-wide font-semibold text-[10px]">
                      Quality Status
                    </p>
                    <p className="mt-1 text-sm font-semibold text-navy-900 capitalize">
                      {qa.quality_status}
                    </p>
                  </div>
                  <div className="bg-slate-50 border border-slate-200 rounded-md p-3">
                    <p className="text-slate-500 uppercase tracking-wide font-semibold text-[10px]">
                      Quality Score
                    </p>
                    <p className="mt-1 text-sm font-mono text-slate-600">
                      null <span className="text-[11px] font-sans">(uncalibrated)</span>
                    </p>
                  </div>
                </div>

                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">
                    Quality Flags
                  </p>
                  {qa.quality_flags.length === 0 ? (
                    <span className="inline-flex items-center gap-1.5 text-xs text-teal-700 font-medium">
                      <CheckCircle2 className="w-4 h-4" />
                      No flags triggered
                    </span>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {qa.quality_flags.map((flag) => (
                        <StatusBadge key={flag} label={flag} tone="amber" dot={false} />
                      ))}
                    </div>
                  )}
                </div>

                <div className="bg-navy-50 border border-navy-100 rounded-md p-3 text-xs text-slate-700 leading-relaxed flex items-start gap-2">
                  <Info className="w-4 h-4 text-teal-700 shrink-0 mt-0.5" />
                  <span>{qa.recommendation}</span>
                </div>

                <div className="overflow-x-auto border border-slate-200 rounded-md">
                  <table className="w-full text-xs">
                    <tbody className="divide-y divide-slate-100 font-mono">
                      <tr>
                        <td className="px-3 py-2 text-slate-500 font-sans">Resolution</td>
                        <td className="px-3 py-2 text-right text-navy-900">
                          {metrics.original_width}×{metrics.original_height} px
                        </td>
                      </tr>
                      <tr>
                        <td className="px-3 py-2 text-slate-500 font-sans">Blur (Laplacian var)</td>
                        <td className="px-3 py-2 text-right text-navy-900">
                          {metrics.blur_laplacian_var}
                        </td>
                      </tr>
                      <tr>
                        <td className="px-3 py-2 text-slate-500 font-sans">Mean Brightness</td>
                        <td className="px-3 py-2 text-right text-navy-900">
                          {metrics.mean_brightness}
                        </td>
                      </tr>
                      <tr>
                        <td className="px-3 py-2 text-slate-500 font-sans">Glare Pixel Ratio</td>
                        <td className="px-3 py-2 text-right text-navy-900">
                          {((metrics.glare_pixel_ratio || 0) * 100).toFixed(2)}%
                        </td>
                      </tr>
                      <tr>
                        <td className="px-3 py-2 text-slate-500 font-sans">Strip Region Heuristic</td>
                        <td className="px-3 py-2 text-right text-navy-900">
                          {stripLoc.strip_region_detected
                            ? `Visible (~${stripLoc.alignment_skew_deg ?? 0}° skew)`
                            : 'Not clearly isolated'}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </SectionCard>

            <SectionCard
              title="YOLOv8 Ten-Pad Detection (Module C & D)"
              subtitle={det.model_path}
              action={<StatusBadge label={detMeta.label} tone={detMeta.tone} />}
            >
              <div className="p-5 space-y-4">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="bg-slate-50 border border-slate-200 rounded-md p-3">
                    <p className="text-slate-500 uppercase tracking-wide font-semibold text-[10px]">
                      Detected Pads
                    </p>
                    <p className="mt-1 text-lg font-semibold font-mono text-navy-900">
                      {det.detected_pad_count} / {det.expected_pad_count}
                    </p>
                  </div>
                  <div className="bg-slate-50 border border-slate-200 rounded-md p-3">
                    <p className="text-slate-500 uppercase tracking-wide font-semibold text-[10px]">
                      Status
                    </p>
                    <p className="mt-1 text-xs font-mono font-semibold text-navy-900">
                      {det.detection_status}
                    </p>
                  </div>
                </div>

                {det.detection_status === 'model_not_configured' ? (
                  <div className="bg-amber-50 border border-amber-200 rounded-md p-4 flex items-start gap-3">
                    <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
                    <div className="text-xs text-amber-900 space-y-1">
                      <p className="font-semibold">YOLOv8 Weights Not Found</p>
                      <p className="leading-relaxed">{det.message}</p>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-600">{det.message}</p>
                )}

                <div className="border border-slate-200 rounded-md overflow-hidden bg-navy-950/5 flex items-center justify-center max-h-64">
                  <img
                    src={apiClient.getImageFileUrl(result.annotated_image_url || result.original_image_url)}
                    alt="Strip visualization"
                    className="max-h-64 w-auto object-contain"
                  />
                </div>
                <p className="text-[11px] text-slate-500">
                  {result.annotated_image_url
                    ? 'Annotated visualization saved to a separate copy under data/exports/vision/.'
                    : 'Displaying original read-only image (no detections to overlay).'}
                </p>
              </div>
            </SectionCard>
          </div>

          {result.cropped_pads?.length > 0 && (
            <SectionCard
              title={`Extracted Reagent Pads (${result.cropped_pads.length})`}
              subtitle="Individual pad crops stored under data/exports/vision/"
            >
              <div className="p-5 grid grid-cols-2 sm:grid-cols-5 gap-3">
                {result.cropped_pads.map((pad) => (
                  <div key={pad.pad_index} className="border border-lab-border rounded-md p-2 text-center bg-white">
                    <img
                      src={apiClient.getImageFileUrl(pad.crop_url)}
                      alt={`Pad ${pad.pad_index}`}
                      className="w-full h-16 object-contain bg-slate-50 rounded"
                    />
                    <p className="mt-1.5 font-mono text-[11px] font-semibold text-navy-900">
                      Pad {String(pad.pad_index).padStart(2, '0')}
                    </p>
                    <p className="text-[10px] text-slate-500 truncate">
                      {pad.class_label} · {(pad.confidence * 100).toFixed(0)}%
                    </p>
                  </div>
                ))}
              </div>
            </SectionCard>
          )}

          <div className="bg-slate-100 border border-slate-200 rounded-lg px-4 py-3 flex items-center gap-2 text-xs text-slate-600">
            <BrainCircuit className="w-4 h-4 text-slate-500 shrink-0" />
            <span>{result.disclaimer}</span>
          </div>
        </div>
      )}

      {analyzing && (
        <div className="lab-card p-6 flex items-center justify-center gap-3 text-sm text-navy-900">
          <ScanLine className="w-5 h-5 text-teal-600 animate-pulse" />
          <span>Running OpenCV preprocessing, quality assessment, and pad detection…</span>
        </div>
      )}
    </div>
  )
}
