export function MetricCard({ title, value, subtitle, icon: Icon, badge, accent = 'navy' }) {
  const iconStyles = {
    navy: 'bg-navy-50 text-navy-800 border-navy-100',
    teal: 'bg-teal-50 text-teal-700 border-teal-100',
    amber: 'bg-amber-50 text-amber-700 border-amber-100',
    rose: 'bg-rose-50 text-rose-700 border-rose-100',
  }

  return (
    <div className="lab-card p-5 flex flex-col justify-between gap-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</p>
          <p className="mt-1.5 text-2xl font-semibold text-navy-900 tracking-tight">{value}</p>
        </div>
        {Icon && (
          <div className={`p-2 rounded-md border ${iconStyles[accent] || iconStyles.navy}`}>
            <Icon className="w-5 h-5" strokeWidth={1.75} />
          </div>
        )}
      </div>
      <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100">
        <span className="text-xs text-slate-500 truncate">{subtitle}</span>
        {badge}
      </div>
    </div>
  )
}
