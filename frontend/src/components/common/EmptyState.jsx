export function EmptyState({ icon: Icon, title, description, footer }) {
  return (
    <div className="py-10 px-6 text-center flex flex-col items-center justify-center">
      {Icon && (
        <div className="w-10 h-10 rounded-full bg-slate-100 text-slate-500 flex items-center justify-center mb-3">
          <Icon className="w-5 h-5" strokeWidth={1.6} />
        </div>
      )}
      <p className="text-sm font-medium text-navy-900">{title}</p>
      <p className="mt-1 text-xs text-slate-500 max-w-md">{description}</p>
      {footer && <div className="mt-4">{footer}</div>}
    </div>
  )
}
