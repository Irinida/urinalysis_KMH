import {
  Activity,
  AlertTriangle,
  BrainCircuit,
  Camera,
  Database,
  FlaskConical,
  FolderCheck,
  GitCompareArrows,
  ImageOff,
  ScanLine,
  Server,
  ShieldAlert,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { MetricCard } from '../components/common/MetricCard'
import { SectionCard } from '../components/common/SectionCard'
import { StatusBadge } from '../components/common/StatusBadge'

export function DashboardPage({ overview, health, loading, error, latencyMs, onRefresh }) {
  const dbConnected = Boolean(overview?.database?.connected)
  const counts = overview?.counts
  const mlModels = overview?.ml_models
  const directories = overview?.directories || health?.directories || []
  const mlStack = overview?.ml_stack || []
  const auditEvents = overview?.recent_audit_events || []

  return (
    <div className="space-y-6">
      <div className="bg-amber-50/90 border border-amber-200 rounded-lg px-4 py-3 flex items-start gap-3">
        <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <div>
          <p className="text-xs font-semibold text-amber-900 uppercase tracking-wide">
            Research Prototype Notice
          </p>
          <p className="text-xs text-amber-800 mt-0.5 leading-relaxed">
            This is a research decision-support prototype. Outputs are not a confirmed clinical
            diagnosis and require appropriate professional review. All statistics below are computed
            live from SQLite records.
          </p>
        </div>
      </div>

      {error && (
        <ErrorBanner
          title="FastAPI Backend Unreachable"
          message={error.message}
          onRetry={onRefresh}
        />
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <MetricCard
          title="Total Coded Samples"
          value={counts ? String(counts.registered_samples) : '—'}
          subtitle={counts ? `${counts.reagent_strips} Roche strip record(s)` : 'Live SQLite count'}
          icon={FlaskConical}
          accent="navy"
          badge={<StatusBadge label="Live DB" tone="navy" />}
        />

        <MetricCard
          title="Samples With Images"
          value={counts ? String(counts.samples_with_images ?? 0) : '—'}
          subtitle="Unique coded samples with baseline/reacted captures"
          icon={Camera}
          accent="teal"
          badge={<StatusBadge label="Acquired" tone="teal" />}
        />

        <MetricCard
          title="Completed Image Analyses"
          value={counts ? String(counts.completed_image_analyses ?? 0) : '—'}
          subtitle="Images processed by OpenCV quality pipeline"
          icon={ScanLine}
          accent="teal"
          badge={<StatusBadge label="Analyzed" tone="teal" />}
        />

        <MetricCard
          title="Pending Analyser Comparisons"
          value={counts ? String(counts.pending_analyser_comparisons ?? 0) : '—'}
          subtitle="Samples awaiting validation comparison snapshot"
          icon={GitCompareArrows}
          accent="amber"
          badge={<StatusBadge label="Pending" tone="amber" />}
        />

        <MetricCard
          title="Manual Review Required"
          value={counts ? String(counts.manual_review_required ?? 0) : '—'}
          subtitle="Discrepancies, unverified units, or flagged decisions"
          icon={AlertTriangle}
          accent="amber"
          badge={<StatusBadge label="Review" tone="amber" />}
        />

        <MetricCard
          title="Invalid / Flagged Images"
          value={counts ? String(counts.invalid_image_records ?? 0) : '—'}
          subtitle="Images flagged for quality review or recapture"
          icon={ImageOff}
          accent={(counts?.invalid_image_records ?? 0) > 0 ? 'rose' : 'navy'}
          badge={
            <StatusBadge
              label={(counts?.invalid_image_records ?? 0) > 0 ? 'Attention' : 'Clear'}
              tone={(counts?.invalid_image_records ?? 0) > 0 ? 'rose' : 'teal'}
            />
          }
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="lab-card px-4 py-3.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Server className="w-4 h-4 text-teal-600" />
            <div>
              <p className="text-xs font-semibold text-navy-900">Backend API</p>
              <p className="text-[11px] font-mono text-slate-500">
                {health ? `v${health.version}${latencyMs !== null ? ` · ${latencyMs} ms` : ''}` : 'Offline'}
              </p>
            </div>
          </div>
          <StatusBadge label={loading ? 'Checking' : health?.status === 'ok' ? 'Online' : 'Offline'} tone={health?.status === 'ok' ? 'teal' : 'rose'} />
        </div>

        <div className="lab-card px-4 py-3.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Database className="w-4 h-4 text-teal-600" />
            <div>
              <p className="text-xs font-semibold text-navy-900">SQLite Database</p>
              <p className="text-[11px] font-mono text-slate-500">
                {overview?.database ? `${overview.database.table_count} tables` : 'Unavailable'}
              </p>
            </div>
          </div>
          <StatusBadge label={dbConnected ? 'Connected' : 'Error'} tone={dbConnected ? 'teal' : 'rose'} />
        </div>

        <div className="lab-card px-4 py-3.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <BrainCircuit className="w-4 h-4 text-amber-600" />
            <div>
              <p className="text-xs font-semibold text-navy-900">Prediction Model</p>
              <p className="text-[11px] font-mono text-slate-500">
                {mlModels ? `${mlModels.artifact_count} artifact(s)` : 'data/models/'}
              </p>
            </div>
          </div>
          <StatusBadge label={mlModels?.model_loaded ? 'Loaded' : 'Not Loaded'} tone={mlModels?.model_loaded ? 'teal' : 'amber'} />
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <SectionCard
          title="ML & Computer Vision Stack"
          subtitle="Live package availability from the local Python environment"
        >
          {mlStack.length === 0 ? (
            <EmptyState
              icon={BrainCircuit}
              title="Stack data unavailable"
              description="Connect to the FastAPI backend to inspect installed CV/ML packages."
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse">
                <thead>
                  <tr>
                    <th className="lab-table-head px-4 py-2">Package</th>
                    <th className="lab-table-head px-4 py-2">Role</th>
                    <th className="lab-table-head px-4 py-2 text-right">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {mlStack.map((pkg) => (
                    <tr key={pkg.name}>
                      <td className="lab-table-cell font-mono text-xs font-medium text-navy-900">
                        {pkg.name}
                        {pkg.version && <span className="ml-1.5 text-slate-400 font-normal">v{pkg.version}</span>}
                      </td>
                      <td className="lab-table-cell text-xs text-slate-600">{pkg.purpose}</td>
                      <td className="lab-table-cell text-right">
                        <StatusBadge label={pkg.installed ? 'Installed' : 'Not installed'} tone={pkg.installed ? 'teal' : 'amber'} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="Local Storage Directories"
          subtitle="Offline directories verified by backend health checks"
        >
          {directories.length === 0 ? (
            <EmptyState icon={FolderCheck} title="Storage status unavailable" description="Start the FastAPI backend to verify offline directories." />
          ) : (
            <div className="divide-y divide-slate-100">
              {directories.map((dir) => (
                <div key={dir.name} className="px-5 py-3 flex items-center justify-between gap-3">
                  <div>
                    <p className="text-sm font-medium text-navy-900 capitalize">{dir.name} directory</p>
                    <p className="text-xs font-mono text-slate-500">{dir.path}</p>
                  </div>
                  <StatusBadge label={dir.exists && dir.writable ? 'Writable' : 'Issue'} tone={dir.exists && dir.writable ? 'teal' : 'rose'} />
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <SectionCard
        title="Recent Audit Trail"
        subtitle="Latest append-only events recorded in SQLite audit_logs"
      >
        {auditEvents.length === 0 ? (
          <EmptyState icon={Activity} title="No audit events recorded yet" description="System operations will appear here chronologically." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="lab-table-head px-4 py-2">Timestamp</th>
                  <th className="lab-table-head px-4 py-2">Action</th>
                  <th className="lab-table-head px-4 py-2">Sample / Entity</th>
                  <th className="lab-table-head px-4 py-2">Actor</th>
                </tr>
              </thead>
              <tbody>
                {auditEvents.map((event) => (
                  <tr key={event.id}>
                    <td className="lab-table-cell font-mono text-[11px] whitespace-nowrap">{new Date(event.created_at).toLocaleString()}</td>
                    <td className="lab-table-cell font-medium text-xs text-navy-900">{event.action}</td>
                    <td className="lab-table-cell font-mono text-xs">{event.entity_id || event.entity_type}</td>
                    <td className="lab-table-cell text-xs text-slate-500">{event.actor}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </div>
  )
}
