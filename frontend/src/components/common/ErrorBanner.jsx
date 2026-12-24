import { AlertTriangle, RefreshCw } from 'lucide-react'

export function ErrorBanner({ title = 'Backend Connection Issue', message, onRetry }) {
  return (
    <div
      role="alert"
      className="bg-rose-50 border border-rose-200 rounded-lg px-4 py-3.5 flex flex-wrap items-center justify-between gap-3"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
        <div>
          <p className="text-sm font-semibold text-rose-900">{title}</p>
          <p className="text-xs text-rose-700 mt-0.5">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-white border border-rose-200 text-xs font-medium text-rose-800 hover:bg-rose-100 transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Retry
        </button>
      )}
    </div>
  )
}
