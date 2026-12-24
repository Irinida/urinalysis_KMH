import { Menu, RefreshCw } from 'lucide-react'
import { StatusBadge } from '../common/StatusBadge'

export function Header({
  activeItem,
  isConnected,
  loading,
  onOpenMobile,
  onRefresh,
  lastChecked,
}) {
  const statusLabel = loading
    ? 'Checking API…'
    : isConnected
      ? 'API Connected'
      : 'API Disconnected'
  const statusTone = loading ? 'navy' : isConnected ? 'teal' : 'rose'

  return (
    <header className="sticky top-0 z-20 bg-white border-b border-lab-border px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobile}
          className="lg:hidden p-2 -ml-2 rounded-md text-slate-600 hover:bg-slate-100"
          aria-label="Open navigation menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <div className="min-w-0">
          <h1 className="text-base sm:text-lg font-semibold text-navy-900 truncate">
            {activeItem?.label}
          </h1>
          <p className="text-xs text-slate-500 truncate hidden sm:block">
            {activeItem?.description}
          </p>
        </div>
      </div>

      <div className="flex items-center gap-3 shrink-0">
        {lastChecked && (
          <span className="hidden md:inline text-[11px] text-slate-400 font-mono">
            Checked {lastChecked.toLocaleTimeString()}
          </span>
        )}
        <StatusBadge label={statusLabel} tone={statusTone} />
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-lab-border bg-white text-xs font-medium text-navy-800 hover:bg-slate-50 disabled:opacity-60 transition-colors"
          title="Re-check FastAPI backend and SQLite health"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>
    </header>
  )
}
