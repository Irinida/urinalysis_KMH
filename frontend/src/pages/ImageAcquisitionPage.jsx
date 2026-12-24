import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  FlaskConical,
  Info,
  Upload,
  X,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { CameraCaptureModal } from '../components/images/CameraCaptureModal'
import { ImageHistoryPanel } from '../components/images/ImageHistoryPanel'
import { apiClient } from '../services/api'

const ALLOWED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_SIZE_BYTES = 15 * 1024 * 1024

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function ImageAcquisitionPage({
  initialSampleId = '',
  onRegisterSample,
  onDataChanged,
}) {
  const fileInputRef = useRef(null)

  const [samples, setSamples] = useState([])
  const [loadingSamples, setLoadingSamples] = useState(true)
  const [selectedSampleId, setSelectedSampleId] = useState(initialSampleId || '')
  const [selectedStripId, setSelectedStripId] = useState('')
  const [captureStage, setCaptureStage] = useState('baseline')

  const [pendingUpload, setPendingUpload] = useState(null)
  const [cameraOpen, setCameraOpen] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState(null)
  const [successMsg, setSuccessMsg] = useState(null)

  const [imagesData, setImagesData] = useState({ total: 0, baseline_count: 0, reacted_count: 0, items: [] })
  const [loadingImages, setLoadingImages] = useState(false)

  const revokePreview = (item) => {
    if (item?.previewUrl) {
      URL.revokeObjectURL(item.previewUrl)
    }
  }

  useEffect(() => {
    return () => revokePreview(pendingUpload)
  }, [pendingUpload])

  const loadSamples = useCallback(async () => {
    setLoadingSamples(true)
    setError(null)
    try {
      const data = await apiClient.listSamples({ limit: 200 })
      const list = data.items || []
      setSamples(list)
      setSelectedSampleId((prev) => {
        if (initialSampleId && list.some((s) => s.sample_id === initialSampleId)) {
          return initialSampleId
        }
        if (prev && list.some((s) => s.sample_id === prev)) return prev
        return list[0]?.sample_id || ''
      })
    } catch (err) {
      setError(err.message || 'Unable to load registered samples.')
    } finally {
      setLoadingSamples(false)
    }
  }, [initialSampleId])

  useEffect(() => {
    loadSamples()
  }, [loadSamples])

  const selectedSample = samples.find((s) => s.sample_id === selectedSampleId) || null
  const availableStrips = selectedSample?.strips || []

  useEffect(() => {
    if (availableStrips.length > 0) {
      setSelectedStripId((prev) =>
        availableStrips.some((st) => st.strip_id === prev) ? prev : availableStrips[0].strip_id,
      )
    } else {
      setSelectedStripId('')
    }
  }, [selectedSampleId, availableStrips])

  const loadSampleImages = useCallback(async (sampleId) => {
    if (!sampleId) {
      setImagesData({ total: 0, baseline_count: 0, reacted_count: 0, items: [] })
      return
    }
    setLoadingImages(true)
    try {
      const data = await apiClient.getSampleImages(sampleId)
      setImagesData(data)
    } catch (err) {
      setError(err.message || 'Unable to load images for the selected sample.')
    } finally {
      setLoadingImages(false)
    }
  }, [])

  useEffect(() => {
    loadSampleImages(selectedSampleId)
  }, [selectedSampleId, loadSampleImages])

  const stageFileForPreview = ({ file, deviceInfo = null, capturedAt = null, source = 'upload' }) => {
    setError(null)
    setSuccessMsg(null)

    if (!file) return
    if (file.type && !ALLOWED_TYPES.includes(file.type)) {
      setError(`Unsupported file type '${file.type}'. Allowed formats: JPEG, PNG, WebP.`)
      return
    }
    if (file.size === 0) {
      setError('Selected file is empty.')
      return
    }
    if (file.size > MAX_SIZE_BYTES) {
      setError('Image exceeds the 15 MB maximum upload limit.')
      return
    }

    const previewUrl = URL.createObjectURL(file)
    setPendingUpload({
      file,
      previewUrl,
      width: null,
      height: null,
      deviceInfo,
      capturedAt: capturedAt || new Date().toISOString(),
      source,
    })

    // Read display dimensions purely for preview without altering the uploaded file
    const img = new window.Image()
    img.onload = () => {
      setPendingUpload((curr) =>
        curr && curr.previewUrl === previewUrl
          ? { ...curr, width: img.naturalWidth, height: img.naturalHeight }
          : curr,
      )
    }
    img.src = previewUrl
  }

  const handleFileChange = (e) => {
    const file = e.target.files?.[0]
    if (file) {
      stageFileForPreview({ file, source: 'upload' })
    }
    e.target.value = ''
  }

  const handleDrop = (e) => {
    e.preventDefault()
    const file = e.dataTransfer.files?.[0]
    if (file) {
      stageFileForPreview({ file, source: 'upload' })
    }
  }

  const handleCameraCaptured = ({ file, width, height, deviceInfo, capturedAt }) => {
    setCameraOpen(false)
    setError(null)
    setSuccessMsg(null)
    const previewUrl = URL.createObjectURL(file)
    setPendingUpload({
      file,
      previewUrl,
      width,
      height,
      deviceInfo,
      capturedAt,
      source: 'camera',
    })
  }

  const handleCancelPending = () => {
    setPendingUpload(null)
    setError(null)
  }

  const handleConfirmUpload = async () => {
    if (!pendingUpload || !selectedSampleId || !selectedStripId || uploading) return
    setUploading(true)
    setError(null)
    setSuccessMsg(null)

    try {
      const formData = new FormData()
      formData.append('sample_id', selectedSampleId)
      formData.append('strip_id', selectedStripId)
      formData.append('capture_stage', captureStage)
      formData.append('capture_source', pendingUpload.source || 'upload')
      if (pendingUpload.capturedAt) {
        formData.append('capture_timestamp', pendingUpload.capturedAt)
      }
      if (pendingUpload.deviceInfo) {
        formData.append('device_info', pendingUpload.deviceInfo)
      }
      formData.append('file', pendingUpload.file, pendingUpload.file.name)

      const saved = await apiClient.uploadImage(formData)
      setPendingUpload(null)
      setSuccessMsg(
        `Saved ${saved.capture_stage} image ${saved.image_id} for ${saved.sample_id} (${saved.strip_id}).`,
      )
      await loadSampleImages(selectedSampleId)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Image upload failed.')
    } finally {
      setUploading(false)
    }
  }

  const handleDeleteImage = async (imageId) => {
    setError(null)
    setSuccessMsg(null)
    try {
      await apiClient.deleteImage(imageId)
      setSuccessMsg(`Deleted image ${imageId}.`)
      await loadSampleImages(selectedSampleId)
      onDataChanged?.()
    } catch (err) {
      setError(err.message || 'Failed to delete image.')
    }
  }

  return (
    <div className="space-y-6">
      <div className="bg-navy-50 border border-navy-100 rounded-lg px-4 py-3 flex items-start gap-3">
        <Info className="w-5 h-5 text-teal-700 shrink-0 mt-0.5" />
        <p className="text-xs text-slate-700 leading-relaxed">
          <strong className="text-navy-900">Research Workflow Notice:</strong> Baseline (unused) and
          reacted Roche Combur 10 strip images are stored separately without modifying the original
          file. Do not delay routine laboratory testing to capture images. Coded sample IDs only —
          original filenames are replaced with safe identifiers.
        </p>
      </div>

      {error && (
        <ErrorBanner title="Image Acquisition Issue" message={error} onRetry={loadSamples} />
      )}

      {successMsg && (
        <div className="bg-teal-50 border border-teal-200 rounded-lg px-4 py-3 flex items-center gap-2.5 text-sm text-teal-800">
          <CheckCircle2 className="w-4 h-4 shrink-0 text-teal-600" />
          <span>{successMsg}</span>
        </div>
      )}

      {loadingSamples ? (
        <div className="lab-card py-12 text-center text-sm text-slate-500">
          Loading registered samples…
        </div>
      ) : samples.length === 0 ? (
        <SectionCard title="Capture or Upload Strip Image">
          <EmptyState
            icon={FlaskConical}
            title="No registered samples available"
            description="Register a coded urine sample with its Roche strip record before acquiring baseline or reacted images."
            footer={
              <button
                type="button"
                onClick={onRegisterSample}
                className="px-4 py-2 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-xs font-medium transition-colors"
              >
                Register Sample First
              </button>
            }
          />
        </SectionCard>
      ) : (
        <SectionCard
          title="Acquire Roche Combur 10 Strip Image"
          subtitle="Step 1–4: Select sample & strip → choose capture stage → capture or upload → preview & save"
        >
          <div className="p-6 space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              <div>
                <label
                  htmlFor="acq-sample-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
                >
                  1. Sample ID
                </label>
                <select
                  id="acq-sample-select"
                  value={selectedSampleId}
                  onChange={(e) => {
                    setSelectedSampleId(e.target.value)
                    setPendingUpload(null)
                    setSuccessMsg(null)
                  }}
                  className="w-full px-3 py-2 rounded-md border border-lab-border bg-white font-mono text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600"
                >
                  {samples.map((s) => (
                    <option key={s.sample_id} value={s.sample_id}>
                      {s.sample_id} ({s.sample_status})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="acq-strip-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-slate-600 mb-1.5"
                >
                  2. Strip Record
                </label>
                <select
                  id="acq-strip-select"
                  value={selectedStripId}
                  onChange={(e) => setSelectedStripId(e.target.value)}
                  disabled={availableStrips.length === 0}
                  className="w-full px-3 py-2 rounded-md border border-lab-border bg-white text-sm text-navy-900 focus:outline-none focus:ring-2 focus:ring-teal-500/30 focus:border-teal-600 disabled:bg-slate-50"
                >
                  {availableStrips.map((st) => (
                    <option key={st.strip_id} value={st.strip_id}>
                      {st.strip_id} — {st.brand} {st.strip_variant} (Lot {st.lot_number})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-600 mb-2">
                3. Capture Stage
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {[
                  {
                    id: 'baseline',
                    title: 'Baseline (Unused Strip)',
                    desc: 'Dry unused reagent pads prior to urine exposure for reference-guided colour calibration.',
                  },
                  {
                    id: 'reacted',
                    title: 'Reacted Strip',
                    desc: 'Strip photographed after dipping and recommended reaction timing.',
                  },
                ].map((stage) => {
                  const active = captureStage === stage.id
                  return (
                    <button
                      key={stage.id}
                      type="button"
                      onClick={() => setCaptureStage(stage.id)}
                      className={`text-left p-4 rounded-lg border-2 transition-colors ${
                        active
                          ? 'border-teal-600 bg-teal-50/50'
                          : 'border-lab-border bg-white hover:border-slate-300'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-navy-900">{stage.title}</span>
                        <StatusBadge
                          label={active ? 'Selected' : 'Stage'}
                          tone={active ? 'teal' : 'slate'}
                        />
                      </div>
                      <p className="mt-1 text-xs text-slate-500 leading-relaxed">{stage.desc}</p>
                    </button>
                  )
                })}
              </div>
            </div>

            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-600 mb-2">
                4. Capture or Upload Image
              </p>

              {!pendingUpload ? (
                <div
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={handleDrop}
                  className="border-2 border-dashed border-slate-300 rounded-lg p-8 text-center bg-slate-50/60 hover:border-teal-500/60 transition-colors space-y-4"
                >
                  <div className="flex flex-wrap items-center justify-center gap-3">
                    <button
                      type="button"
                      onClick={() => setCameraOpen(true)}
                      className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-sm font-medium transition-colors"
                    >
                      <Camera className="w-4 h-4" />
                      Capture with Camera
                    </button>
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md bg-navy-800 hover:bg-navy-700 text-white text-sm font-medium transition-colors"
                    >
                      <Upload className="w-4 h-4" />
                      Upload Image File
                    </button>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={handleFileChange}
                      className="hidden"
                    />
                  </div>
                  <p className="text-xs text-slate-500">
                    Or drag and drop a JPEG, PNG, or WebP file (max 15 MB). Original image bytes
                    are preserved without modification.
                  </p>
                </div>
              ) : (
                <div className="border border-lab-border rounded-lg overflow-hidden bg-white">
                  <div className="px-4 py-3 bg-slate-50 border-b border-lab-border flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-navy-900">Ready to Save</span>
                      <StatusBadge
                        label={captureStage === 'baseline' ? 'Baseline' : 'Reacted'}
                        tone={captureStage === 'baseline' ? 'navy' : 'teal'}
                      />
                    </div>
                    <button
                      type="button"
                      onClick={handleCancelPending}
                      disabled={uploading}
                      className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-rose-700"
                    >
                      <X className="w-3.5 h-3.5" />
                      Discard
                    </button>
                  </div>

                  <div className="p-4 grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
                    <div className="lg:col-span-2 bg-navy-950/5 border border-slate-200 rounded-md flex items-center justify-center max-h-96 overflow-hidden">
                      <img
                        src={pendingUpload.previewUrl}
                        alt="Selected strip preview"
                        className="max-h-96 w-auto object-contain"
                      />
                    </div>

                    <div className="space-y-4">
                      <dl className="text-xs space-y-2 border border-slate-200 rounded-md p-3.5 bg-slate-50">
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">Sample ID</dt>
                          <dd className="font-mono font-semibold text-navy-900">{selectedSampleId}</dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">Strip ID</dt>
                          <dd className="font-mono text-navy-900">{selectedStripId}</dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">Stage</dt>
                          <dd className="capitalize font-medium text-navy-900">{captureStage}</dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">Source</dt>
                          <dd className="capitalize text-slate-700">{pendingUpload.source}</dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">Dimensions</dt>
                          <dd className="font-mono text-slate-700">
                            {pendingUpload.width && pendingUpload.height
                              ? `${pendingUpload.width}×${pendingUpload.height}`
                              : 'Detecting…'}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">File Size</dt>
                          <dd className="font-mono text-slate-700">
                            {formatBytes(pendingUpload.file.size)}
                          </dd>
                        </div>
                        <div className="flex justify-between gap-2">
                          <dt className="text-slate-500">Timestamp</dt>
                          <dd className="font-mono text-[11px] text-slate-700">
                            {new Date(pendingUpload.capturedAt).toLocaleString()}
                          </dd>
                        </div>
                      </dl>

                      <div className="bg-amber-50 border border-amber-200 rounded-md px-3 py-2 flex items-start gap-2 text-[11px] text-amber-900">
                        <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-700" />
                        <span>
                          Verify all 10 pads are visible before confirming. Existing images are
                          never overwritten.
                        </span>
                      </div>

                      <div className="flex flex-col gap-2">
                        <button
                          type="button"
                          onClick={handleConfirmUpload}
                          disabled={uploading || !selectedStripId}
                          className="w-full px-4 py-2.5 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-sm font-medium disabled:opacity-60 transition-colors"
                        >
                          {uploading ? 'Saving Image…' : 'Confirm & Save Image'}
                        </button>
                        <button
                          type="button"
                          onClick={handleCancelPending}
                          disabled={uploading}
                          className="w-full px-4 py-2 rounded-md border border-lab-border bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 transition-colors"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </SectionCard>
      )}

      {selectedSampleId && (
        <SectionCard
          title={`Sample-Linked Image History — ${selectedSampleId}`}
          subtitle="All baseline and reacted strip images recorded for this coded sample"
        >
          <ImageHistoryPanel
            imagesData={imagesData}
            loading={loadingImages}
            onDeleteImage={handleDeleteImage}
          />
        </SectionCard>
      )}

      {cameraOpen && (
        <CameraCaptureModal
          onCapture={handleCameraCaptured}
          onClose={() => setCameraOpen(false)}
        />
      )}
    </div>
  )
}
