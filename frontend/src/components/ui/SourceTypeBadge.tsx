import { Database, Globe, FileText, Code } from 'lucide-react';
import type { SourceType } from '../../types';

const typeConfig: Record<SourceType, { icon: typeof Database; label: string; color: string }> = {
  database: { icon: Database, label: 'SQL DB', color: 'bg-purple-50 text-purple-700 border-purple-200' },
  api: { icon: Code, label: 'REST API', color: 'bg-orange-50 text-orange-700 border-orange-200' },
  scraping: { icon: Globe, label: 'Scraping', color: 'bg-teal-50 text-teal-700 border-teal-200' },
  file: { icon: FileText, label: 'File', color: 'bg-sky-50 text-sky-700 border-sky-200' },
};

interface SourceTypeBadgeProps {
  type: SourceType;
}

export default function SourceTypeBadge({ type }: SourceTypeBadgeProps) {
  const config = typeConfig[type] ?? typeConfig.file;
  const Icon = config.icon;
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-md border ${config.color}`}
    >
      <Icon size={12} />
      {config.label}
    </span>
  );
}
