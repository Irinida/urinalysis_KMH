const TONE_CLASSES = {
  teal: 'bg-teal-50 text-teal-700 border-teal-200',
  navy: 'bg-navy-50 text-navy-800 border-navy-100',
  amber: 'bg-amber-50 text-amber-800 border-amber-200',
  rose: 'bg-rose-50 text-rose-700 border-rose-200',
  slate: 'bg-slate-100 text-slate-600 border-slate-200',
}

const DOT_CLASSES = {
  teal: 'bg-teal-500',
  navy: 'bg-navy-700',
  amber: 'bg-amber-500',
  rose: 'bg-rose-500',
  slate: 'bg-slate-400',
}

export function StatusBadge({ label, tone = 'slate', dot = true }) {
  const toneClass = TONE_CLASSES[tone] || TONE_CLASSES.slate
  const dotClass = DOT_CLASSES[tone] || DOT_CLASSES.slate

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${toneClass}`}
    >
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${dotClass}`} />}
      {label}
    </span>
  )
}
