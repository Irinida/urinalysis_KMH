import { SAMPLE_STATUS_META } from '../../constants/samples'
import { StatusBadge } from './StatusBadge'

export function SampleStatusBadge({ status }) {
  const meta = SAMPLE_STATUS_META[status] || { label: status || 'Unknown', tone: 'slate' }
  return <StatusBadge label={meta.label} tone={meta.tone} />
}
