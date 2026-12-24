export const ROCHE_STRIP_VARIANTS = [
  'Combur 10 Test M',
  'Combur 10 Test UX',
  'Combur 10 Test',
  'Combur 10 Test S',
  'Other Roche 10-Pad Variant',
]

export const SAMPLE_STATUS_META = {
  registered: { label: 'Registered', tone: 'navy' },
  baseline_captured: { label: 'Baseline Captured', tone: 'teal' },
  reacted_captured: { label: 'Reacted Captured', tone: 'teal' },
  analyzed: { label: 'Analyzed', tone: 'teal' },
  flagged: { label: 'Flagged for Review', tone: 'amber' },
  reviewed: { label: 'Reviewed', tone: 'navy' },
  archived: { label: 'Archived', tone: 'slate' },
}

export const SAMPLE_STATUS_OPTIONS = Object.entries(SAMPLE_STATUS_META).map(([value, meta]) => ({
  value,
  label: meta.label,
}))

export function getTodayIsoDate() {
  const now = new Date()
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}
