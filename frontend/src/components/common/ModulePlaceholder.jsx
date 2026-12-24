import { CheckCircle2, Info } from 'lucide-react'
import { SectionCard } from './SectionCard'
import { StatusBadge } from './StatusBadge'

export function ModulePlaceholder({
  icon: Icon,
  title,
  phaseLabel = 'Foundation Ready',
  summary,
  requirements = [],
  dataPath,
  note,
}) {
  return (
    <div className="space-y-5">
      <div className="lab-card p-6 flex flex-col sm:flex-row sm:items-start gap-4">
        <div className="w-11 h-11 rounded-lg bg-navy-50 border border-navy-100 text-navy-800 flex items-center justify-center shrink-0">
          {Icon && <Icon className="w-5 h-5" strokeWidth={1.75} />}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-base font-semibold text-navy-900">{title}</h2>
            <StatusBadge label={phaseLabel} tone="navy" />
          </div>
          <p className="mt-2 text-sm text-slate-600 leading-relaxed">{summary}</p>
          {dataPath && (
            <p className="mt-3 text-xs text-slate-500">
              Target module path:{' '}
              <code className="font-mono bg-slate-100 text-navy-800 px-1.5 py-0.5 rounded">
                {dataPath}
              </code>
            </p>
          )}
        </div>
      </div>

      {requirements.length > 0 && (
        <SectionCard
          title="Planned Module Scope"
          subtitle="Architectural responsibilities reserved for subsequent implementation prompts"
        >
          <ul className="divide-y divide-slate-100">
            {requirements.map((item) => (
              <li key={item} className="px-5 py-3 flex items-start gap-2.5 text-sm text-slate-700">
                <CheckCircle2 className="w-4 h-4 text-teal-600 shrink-0 mt-0.5" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </SectionCard>
      )}

      {note && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex items-start gap-2.5">
          <Info className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
          <p className="text-xs text-amber-900 leading-relaxed">{note}</p>
        </div>
      )}
    </div>
  )
}
