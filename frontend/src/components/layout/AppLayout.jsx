import { useState } from 'react'
import { NAV_ITEMS } from '../../constants/navigation'
import { Header } from './Header'
import { Sidebar } from './Sidebar'

export function AppLayout({
  activePage,
  onSelectPage,
  isConnected,
  loading,
  onRefresh,
  lastChecked,
  children,
}) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const activeItem = NAV_ITEMS.find((item) => item.id === activePage) || NAV_ITEMS[0]

  return (
    <div className="min-h-screen flex bg-lab-bg">
      <Sidebar
        activePage={activePage}
        onSelectPage={onSelectPage}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <Header
          activeItem={activeItem}
          isConnected={isConnected}
          loading={loading}
          onOpenMobile={() => setMobileOpen(true)}
          onRefresh={onRefresh}
          lastChecked={lastChecked}
        />

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          {children}
        </main>

        <footer className="px-4 sm:px-6 lg:px-8 py-3 border-t border-lab-border bg-white/70 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
          <span>NALAM THEDI — Reference-Guided Quality-Adaptive Urinalysis System (RG-QAUS)</span>
          <span>Research prototype · Not validated for clinical diagnosis</span>
        </footer>
      </div>
    </div>
  )
}
