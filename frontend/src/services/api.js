const RAW_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '')

export const API_BASE_DISPLAY = RAW_BASE_URL || 'Vite Proxy → http://127.0.0.1:8000'

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'NETWORK_ERROR', path = '' } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.path = path
  }
}

async function requestJson(path, { timeoutMs = 6000, ...options } = {}) {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
  const url = `${RAW_BASE_URL}${path}`

  try {
    const response = await fetch(url, {
      ...options,
      headers: {
        Accept: 'application/json',
        ...(options.headers || {}),
      },
      signal: controller.signal,
    })

    const contentType = response.headers.get('content-type') || ''
    const isJson = contentType.includes('application/json')
    const data = isJson ? await response.json() : null

    if (!response.ok) {
      const firstValidationDetail = Array.isArray(data?.error?.details) && data.error.details.length > 0
        ? data.error.details[0]?.msg
        : null
      const apiMessage = firstValidationDetail
        ? firstValidationDetail.replace(/^Value error,\s*/i, '')
        : data?.error?.message || data?.detail || `Request failed with status ${response.status}`
      throw new ApiError(apiMessage, {
        status: response.status,
        code: data?.error?.code || `HTTP_${response.status}`,
        path,
      })
    }

    if (!isJson) {
      throw new ApiError('Unexpected non-JSON response received from backend.', {
        status: response.status,
        code: 'INVALID_RESPONSE',
        path,
      })
    }

    return data
  } catch (err) {
    if (err instanceof ApiError) {
      throw err
    }
    if (err.name === 'AbortError') {
      throw new ApiError('Backend request timed out. Verify FastAPI server is running.', {
        code: 'TIMEOUT',
        path,
      })
    }
    throw new ApiError(
      'Unable to reach the FastAPI backend. Ensure it is started on port 8000.',
      { code: 'BACKEND_UNREACHABLE', path },
    )
  } finally {
    clearTimeout(timeoutId)
  }
}

export const apiClient = {
  getLiveness: () => requestJson('/health'),
  getHealth: () => requestJson('/api/v1/health'),
  getDatabaseHealth: () => requestJson('/api/v1/health/db'),
  getSystemOverview: () => requestJson('/api/v1/system/overview'),

  getNextSampleId: () => requestJson('/api/samples/next-id'),
  listSamples: ({ search = '', status = '', limit = 100, offset = 0 } = {}) => {
    const params = new URLSearchParams()
    if (search.trim()) params.set('search', search.trim())
    if (status) params.set('status', status)
    params.set('limit', String(limit))
    params.set('offset', String(offset))
    return requestJson(`/api/samples?${params.toString()}`)
  },
  getSample: (sampleId) => requestJson(`/api/samples/${encodeURIComponent(sampleId)}`),
  createSample: (payload) =>
    requestJson('/api/samples', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateSample: (sampleId, payload) =>
    requestJson(`/api/samples/${encodeURIComponent(sampleId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteSample: (sampleId) =>
    requestJson(`/api/samples/${encodeURIComponent(sampleId)}`, {
      method: 'DELETE',
    }),

  uploadImage: (formData) =>
    requestJson('/api/images/upload', {
      method: 'POST',
      body: formData,
      timeoutMs: 30000,
    }),
  getImage: (imageId) => requestJson(`/api/images/${encodeURIComponent(imageId)}`),
  getSampleImages: (sampleId, { stripId = '', captureStage = '' } = {}) => {
    const params = new URLSearchParams()
    if (stripId) params.set('strip_id', stripId)
    if (captureStage) params.set('capture_stage', captureStage)
    const qs = params.toString()
    return requestJson(`/api/images/sample/${encodeURIComponent(sampleId)}${qs ? `?${qs}` : ''}`)
  },
  deleteImage: (imageId) =>
    requestJson(`/api/images/${encodeURIComponent(imageId)}`, {
      method: 'DELETE',
    }),
  getImageFileUrl: (fileUrl) => `${RAW_BASE_URL}${fileUrl}`,

  analyzeImage: (imageId) =>
    requestJson(`/api/vision/analyze/${encodeURIComponent(imageId)}`, {
      method: 'POST',
      timeoutMs: 60000,
    }),
  getVisionResults: (imageId) =>
    requestJson(`/api/vision/results/${encodeURIComponent(imageId)}`),

  extractFeatures: (imageId, borderMarginRatio = 0.18) =>
    requestJson(
      `/api/features/extract/${encodeURIComponent(imageId)}?border_margin_ratio=${encodeURIComponent(borderMarginRatio)}`,
      { method: 'POST', timeoutMs: 30000 },
    ),
  getSampleFeatures: (sampleId) =>
    requestJson(`/api/features/sample/${encodeURIComponent(sampleId)}`),

  getPredictionModelStatus: () => requestJson('/api/predictions/model-status'),
  analyzeSamplePredictions: (sampleId, imageId = '') => {
    const qs = imageId ? `?image_id=${encodeURIComponent(imageId)}` : ''
    return requestJson(`/api/predictions/analyze/${encodeURIComponent(sampleId)}${qs}`, {
      method: 'POST',
      timeoutMs: 30000,
    })
  },
  getSamplePredictions: (sampleId) =>
    requestJson(`/api/predictions/sample/${encodeURIComponent(sampleId)}`),

  importAnalyserCsv: (formData) =>
    requestJson('/api/analyser/import', {
      method: 'POST',
      body: formData,
      timeoutMs: 30000,
    }),
  addManualAnalyserEntry: (payload) =>
    requestJson('/api/analyser/manual-entry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getSampleAnalyserRecords: (sampleId) =>
    requestJson(`/api/analyser/sample/${encodeURIComponent(sampleId)}`),
  compareSampleWithAnalyser: (sampleId, confirmedEquivalences = null) =>
    requestJson(`/api/validation/compare/${encodeURIComponent(sampleId)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(confirmedEquivalences),
    }),
  getSampleValidation: (sampleId) =>
    requestJson(`/api/validation/sample/${encodeURIComponent(sampleId)}`),

  evaluateDecision: (sampleId) =>
    requestJson(`/api/decision/evaluate/${encodeURIComponent(sampleId)}`, {
      method: 'POST',
      timeoutMs: 15000,
    }),
  getDecision: (sampleId) =>
    requestJson(`/api/decision/${encodeURIComponent(sampleId)}`),

  generateReport: (sampleId) =>
    requestJson(`/api/reports/generate/${encodeURIComponent(sampleId)}`, {
      method: 'POST',
      timeoutMs: 30000,
    }),
  listReports: () => requestJson('/api/reports'),
  getReportDownloadUrl: (downloadUrl) => `${RAW_BASE_URL}${downloadUrl}`,

  listAuditLogs: ({ action = '', sampleId = '', limit = 100, offset = 0 } = {}) => {
    const params = new URLSearchParams()
    if (action) params.set('action', action)
    if (sampleId.trim()) params.set('sample_id', sampleId.trim())
    params.set('limit', String(limit))
    params.set('offset', String(offset))
    return requestJson(`/api/audit?${params.toString()}`)
  },
  recordManualReview: (payload) =>
    requestJson('/api/audit/manual-review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
}
