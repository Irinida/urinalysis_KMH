import { Microscope, WifiOff, X } from 'lucide-react'
import { NAV_ITEMS } from '../../constants/navigation'

export function Sidebar({ activePage, onSelectPage, mobileOpen, onCloseMobile }) {
  const handleSelect = (id) => {
    onSelectPage(id)
    onCloseMobile?.()
  }

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-navy-950/50 lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-navy-900 text-slate-200 flex flex-col border-r border-navy-800 transform transition-transform duration-200 lg:static lg:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="px-5 py-4 border-b border-navy-800 flex items-center justify-between gap-2">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-lg bg-teal-600/20 border border-teal-500/40 text-teal-400 flex items-center justify-center shrink-0">
              <Microscope className="w-5 h-5" strokeWidth={1.75} />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-white tracking-wide truncate">
                NALAM THEDI
              </p>
              <p className="text-[11px] text-teal-300/90 font-medium truncate">
                RG-QAUS · Research
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCloseMobile}
            className="lg:hidden p-1 rounded text-slate-400 hover:text-white hover:bg-navy-800"
            aria-label="Close navigation menu"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto py-4 px-3 space-y-1" aria-label="Main Navigation">
          <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-widest text-slate-400">
            Laboratory Modules
          </p>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const isActive = activePage === item.id

            return (
              <button
                key={item.id}
                type="button"
                onClick={() => handleSelect(item.id)}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors border-l-2 ${
                  isActive
                    ? 'bg-navy-800 text-white border-teal-400'
                    : 'text-slate-300 border-transparent hover:bg-navy-800/60 hover:text-white'
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${isActive ? 'text-teal-400' : 'text-slate-400'}`}
                  strokeWidth={1.8}
                />
                <span className="truncate">{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="p-4 border-t border-navy-800 bg-navy-950/40">
          <div className="flex items-center gap-2 text-xs text-slate-300">
            <WifiOff className="w-3.5 h-3.5 text-teal-400 shrink-0" />
            <span className="font-medium">Offline-First Mode</span>
          </div>
          <p className="mt-1 text-[11px] text-slate-400 leading-relaxed">
            Local SQLite & file storage. No cloud dependency.
          </p>
        </div>
      </aside>
    </>
  )
}
