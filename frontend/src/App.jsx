import { useState } from 'react'
import { AppLayout } from './components/layout/AppLayout'
import { useSystemHealth } from './hooks/useSystemHealth'
import { AnalyserComparisonPage } from './pages/AnalyserComparisonPage'
import { AuditHistoryPage } from './pages/AuditHistoryPage'
import { ColourFeaturesPage } from './pages/ColourFeaturesPage'
import { DashboardPage } from './pages/DashboardPage'
import { ImageAcquisitionPage } from './pages/ImageAcquisitionPage'
import { ImageAnalysisPage } from './pages/ImageAnalysisPage'
import { RegisterSamplePage } from './pages/RegisterSamplePage'
import { ReportsPage } from './pages/ReportsPage'
import { SampleDetailPage } from './pages/SampleDetailPage'
import { SampleRecordsPage } from './pages/SampleRecordsPage'
import { SettingsPage } from './pages/SettingsPage'

export default function App() {
  const [activePage, setActivePage] = useState('dashboard')
  const [selectedSampleId, setSelectedSampleId] = useState(null)
  const [acquireSampleId, setAcquireSampleId] = useState('')
  const { overview, health, loading, error, lastChecked, latencyMs, isConnected, refresh } =
    useSystemHealth()

  const handleSelectPage = (pageId) => {
    setSelectedSampleId(null)
    if (pageId !== 'image-acquisition') {
      setAcquireSampleId('')
    }
    setActivePage(pageId)
  }

  const handleViewSample = (sampleId) => {
    setSelectedSampleId(sampleId)
    setActivePage('sample-records')
  }

  const handleAcquireImages = (sampleId) => {
    setAcquireSampleId(sampleId)
    setSelectedSampleId(null)
    setActivePage('image-acquisition')
  }

  const renderPage = () => {
    if (activePage === 'sample-records' && selectedSampleId) {
      return (
        <SampleDetailPage
          sampleId={selectedSampleId}
          onBack={() => setSelectedSampleId(null)}
          onDeleted={() => setSelectedSampleId(null)}
          onDataChanged={refresh}
          onAcquireImages={handleAcquireImages}
        />
      )
    }

    switch (activePage) {
      case 'dashboard':
        return (
          <DashboardPage
            overview={overview}
            health={health}
            loading={loading}
            error={error}
            latencyMs={latencyMs}
            onRefresh={refresh}
          />
        )
      case 'register-sample':
        return (
          <RegisterSamplePage
            onSampleCreated={refresh}
            onViewSample={handleViewSample}
            onGoToRecords={() => handleSelectPage('sample-records')}
          />
        )
      case 'sample-records':
        return (
          <SampleRecordsPage
            onViewSample={handleViewSample}
            onRegisterSample={() => handleSelectPage('register-sample')}
            onDataChanged={refresh}
          />
        )
      case 'image-acquisition':
        return (
          <ImageAcquisitionPage
            initialSampleId={acquireSampleId}
            onRegisterSample={() => handleSelectPage('register-sample')}
            onDataChanged={refresh}
          />
        )
      case 'image-analysis':
        return (
          <ImageAnalysisPage
            onGoToAcquisition={() => handleSelectPage('image-acquisition')}
            onDataChanged={refresh}
          />
        )
      case 'colour-features':
        return (
          <ColourFeaturesPage
            onGoToAnalysis={() => handleSelectPage('image-analysis')}
            onDataChanged={refresh}
          />
        )
      case 'analyser-comparison':
        return (
          <AnalyserComparisonPage
            onDataChanged={refresh}
            onRegisterSample={() => handleSelectPage('register-sample')}
          />
        )
      case 'reports':
        return <ReportsPage onDataChanged={refresh} />
      case 'audit-history':
        return <AuditHistoryPage />
      case 'settings':
        return <SettingsPage health={health} overview={overview} onRefresh={refresh} />
      default:
        return (
          <DashboardPage
            overview={overview}
            health={health}
            loading={loading}
            error={error}
            latencyMs={latencyMs}
            onRefresh={refresh}
          />
        )
    }
  }

  return (
    <AppLayout
      activePage={activePage}
      onSelectPage={handleSelectPage}
      isConnected={isConnected}
      loading={loading}
      onRefresh={refresh}
      lastChecked={lastChecked}
    >
      {renderPage()}
    </AppLayout>
  )
}
