import {
  Activity,
  Camera,
  ClipboardList,
  FileBarChart2,
  FlaskConical,
  GitCompareArrows,
  LayoutDashboard,
  Palette,
  ScanLine,
  Settings,
} from 'lucide-react'

export const NAV_ITEMS = [
  {
    id: 'dashboard',
    label: 'Dashboard',
    icon: LayoutDashboard,
    description: 'System health, database connectivity, and offline research readiness.',
  },
  {
    id: 'register-sample',
    label: 'Register Sample',
    icon: FlaskConical,
    description: 'Register coded urine samples and reagent strip metadata.',
  },
  {
    id: 'sample-records',
    label: 'Sample Records',
    icon: ClipboardList,
    description: 'Browse and inspect registered samples stored in local SQLite.',
  },
  {
    id: 'image-acquisition',
    label: 'Image Acquisition',
    icon: Camera,
    description: 'Capture or upload baseline (unused) and reacted Roche Combur 10 strip images.',
  },
  {
    id: 'image-analysis',
    label: 'Image Analysis',
    icon: ScanLine,
    description: 'Quality assessment, ten-pad detection, and pad extraction.',
  },
  {
    id: 'colour-features',
    label: 'Colour Features',
    icon: Palette,
    description: 'Border-excluded LAB/HSV colour extraction and baseline-referenced Delta-E comparison.',
  },
  {
    id: 'analyser-comparison',
    label: 'Analyser Comparison',
    icon: GitCompareArrows,
    description: 'Compare verified model outputs with matched automated analyser readings.',
  },
  {
    id: 'reports',
    label: 'Reports',
    icon: FileBarChart2,
    description: 'Generate structured offline research reports and export artifacts.',
  },
  {
    id: 'audit-history',
    label: 'Audit History',
    icon: Activity,
    description: 'Chronological append-only audit trail of laboratory and system actions.',
  },
  {
    id: 'settings',
    label: 'Settings',
    icon: Settings,
    description: 'Local environment configuration, diagnostics, and API verification.',
  },
]
