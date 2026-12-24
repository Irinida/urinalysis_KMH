import { useState } from 'react'
import {
  ChevronDown,
  ChevronUp,
  Image as ImageIcon,
  Maximize2,
  Trash2,
  X,
} from 'lucide-react'
import { apiClient } from '../../services/api'
import { EmptyState } from '../common/EmptyState'
import { StatusBadge } from '../common/StatusBadge'

function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export function ImageHistoryPanel({
  imagesData,
  loading = false,
  onDeleteImage,
  emptyAction = null,
}) {
  const [stageFilter, setStageFilter] = useState('all')
  const [expandedMeta, setExpandedMeta] = useState({})
  const [previewItem, setPreviewItem] = useState(null)
  const [pendingDelete, setPendingDelete] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const items = imagesData?.items || []
  const filtered =
    stageFilter === 'all' ? items : items.filter((img) => img.capture_stage === stageFilter)

  const toggleMeta = (imageId) => {
    setExpandedMeta((prev) => ({ ...prev, [imageId]: !prev[imageId] }))
  }

  const handleConfirmDelete = async () => {
    if (!pendingDelete || deleting) return
    setDeleting(true)
    try {
      await onDeleteImage?.(pendingDelete.image_id)
      setPendingDelete(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div>
      <div className="px-5 py-3 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3 bg-slate-50/50">
        <div className="flex items-center gap-1.5">
          {[
            { id: 'all', label: `All (${imagesData?.total ?? items.length})` },
            { id: 'baseline', label: `Baseline (${imagesData?.baseline_count ?? 0})` },
            { id: 'reacted', label: `Reacted (${imagesData?.reacted_count ?? 0})` },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setStageFilter(tab.id)}
              className={`px-3 py-1 rounded-md text-xs font-medium transition-colors ${
                stageFilter === tab.id
                  ? 'bg-navy-800 text-white'
                  : 'bg-white border border-lab-border text-slate-600 hover:text-navy-900'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
        <span className="text-[11px] text-slate-500">
          Original unmodified files stored locally under <code className="font-mono">data/uploads/</code>
        </span>
      </div>

      {loading ? (
        <div className="py-10 text-center text-sm text-slate-500">Loading image history…</div>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={ImageIcon}
          title={
            stageFilter === 'all'
              ? 'No strip images recorded for this sample'
              : `No ${stageFilter} images recorded`
          }
          description="Baseline (unused) and reacted images are stored separately and multiple images per stage are supported. Not every sample requires both stages."
          footer={emptyAction}
        />
      ) : (
        <div className="p-5 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filtered.map((img) => {
            const meta = img.metadata || {}
            const isMetaOpen = Boolean(expandedMeta[img.image_id])
            const fullUrl = apiClient.getImageFileUrl(img.file_url)

            return (
              <article
                key={img.image_id}
                className="border border-lab-border rounded-lg overflow-hidden bg-white flex flex-col"
              >
                <div className="relative bg-slate-100 aspect-[4/3] overflow-hidden group">
                  <img
                    src={fullUrl}
                    alt={`${img.capture_stage} strip image for ${img.sample_id}`}
                    className="w-full h-full object-contain bg-navy-950/5"
                  />
                  <button
                    type="button"
                    onClick={() => setPreviewItem(img)}
                    className="absolute top-2 right-2 p-1.5 rounded-md bg-navy-900/75 text-white opacity-90 hover:opacity-100 transition-opacity"
                    title="Enlarge image"
                    aria-label="Enlarge image"
                  >
                    <Maximize2 className="w-3.5 h-3.5" />
                  </button>
                  <div className="absolute top-2 left-2 flex gap-1.5">
                    <StatusBadge
                      label={img.capture_stage === 'baseline' ? 'Baseline' : 'Reacted'}
                      tone={img.capture_stage === 'baseline' ? 'navy' : 'teal'}
                    />
                  </div>
                </div>

                <div className="p-3.5 space-y-2.5 flex-1 flex flex-col">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-mono text-xs font-semibold text-navy-900 truncate">
                        {img.image_id}
                      </p>
                      <p className="text-[11px] font-mono text-slate-500 truncate mt-0.5">
                        {img.sample_id} · {img.strip_id}
                      </p>
                    </div>
                    <StatusBadge label={img.image_status} tone="teal" dot={false} />
                  </div>

                  <div className="text-[11px] text-slate-600 space-y-0.5 border-t border-slate-100 pt-2">
                    <p>
                      <span className="text-slate-400">Captured:</span>{' '}
                      <span className="font-mono">
                        {img.capture_timestamp
                          ? new Date(img.capture_timestamp).toLocaleString()
                          : '—'}
                      </span>
                    </p>
                    <p>
                      <span className="text-slate-400">Spec:</span>{' '}
                      <span className="font-mono">
                        {meta.format} · {meta.width}×{meta.height} · {formatBytes(meta.file_size_bytes)}
                      </span>
                    </p>
                  </div>

                  <div className="mt-auto pt-2 flex items-center justify-between border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => toggleMeta(img.image_id)}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-navy-700 hover:text-teal-700"
                    >
                      {isMetaOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      Metadata
                    </button>

                    {onDeleteImage && (
                      <button
                        type="button"
                        onClick={() => setPendingDelete(img)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400 hover:text-rose-700"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        Delete
                      </button>
                    )}
                  </div>

                  {isMetaOpen && (
                    <dl className="text-[11px] bg-slate-50 rounded p-2.5 space-y-1 border border-slate-100 font-mono text-slate-600">
                      <div className="flex justify-between gap-2">
                        <dt className="text-slate-400">EXIF:</dt>
                        <dd>{meta.exif_available ? 'Present' : 'Not available'}</dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-slate-400">Camera:</dt>
                        <dd className="truncate">{meta.camera_info || 'Not provided'}</dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-slate-400">Source:</dt>
                        <dd>{meta.capture_source || 'upload'}</dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-slate-400">TS Origin:</dt>
                        <dd>{meta.capture_timestamp_source || 'upload_time'}</dd>
                      </div>
                      <div className="pt-1 border-t border-slate-200">
                        <dt className="text-slate-400 mb-0.5">SHA-256:</dt>
                        <dd className="break-all text-[10px]">{meta.sha256 || '—'}</dd>
                      </div>
                    </dl>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      )}

      {previewItem && (
        <div
          className="fixed inset-0 z-50 bg-navy-950/80 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => setPreviewItem(null)}
        >
          <div
            className="bg-white rounded-lg shadow-2xl max-w-4xl w-full overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-lab-border flex items-center justify-between">
              <div className="flex items-center gap-2 min-w-0">
                <span className="font-mono text-xs font-semibold text-navy-900">
                  {previewItem.image_id}
                </span>
                <StatusBadge
                  label={previewItem.capture_stage === 'baseline' ? 'Baseline' : 'Reacted'}
                  tone={previewItem.capture_stage === 'baseline' ? 'navy' : 'teal'}
                />
                <span className="text-xs font-mono text-slate-500 truncate">
                  {previewItem.sample_id} · {previewItem.strip_id}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setPreviewItem(null)}
                className="p-1 rounded text-slate-400 hover:text-navy-900"
                aria-label="Close preview"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="bg-navy-950 flex items-center justify-center max-h-[75vh] overflow-auto">
              <img
                src={apiClient.getImageFileUrl(previewItem.file_url)}
                alt={`${previewItem.capture_stage} preview`}
                className="max-h-[75vh] w-auto object-contain"
              />
            </div>
          </div>
        </div>
      )}

      {pendingDelete && (
        <div
          className="fixed inset-0 z-50 bg-navy-950/50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border border-lab-border rounded-lg shadow-lg max-w-md w-full p-6 space-y-4">
            <h3 className="text-base font-semibold text-navy-900">Delete Stored Image?</h3>
            <p className="text-sm text-slate-600 leading-relaxed">
              This will permanently remove{' '}
              <code className="font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded font-semibold text-navy-900">
                {pendingDelete.image_id}
              </code>{' '}
              ({pendingDelete.capture_stage}) and delete its file from{' '}
              <code className="font-mono text-xs">data/uploads/{pendingDelete.sample_id}/</code>. An
              audit entry will be retained.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setPendingDelete(null)}
                disabled={deleting}
                className="px-3.5 py-2 rounded-md border border-lab-border bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmDelete}
                disabled={deleting}
                className="px-3.5 py-2 rounded-md bg-rose-600 hover:bg-rose-700 text-white text-xs font-medium disabled:opacity-60"
              >
                {deleting ? 'Deleting…' : 'Confirm Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
