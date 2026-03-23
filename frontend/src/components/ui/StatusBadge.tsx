import type { ReportStatus } from '../../types';

const statusStyles: Record<ReportStatus, string> = {
  pending: 'bg-yellow-50 text-yellow-700 border-yellow-200',
  processing: 'bg-blue-50 text-blue-700 border-blue-200',
  completed: 'bg-green-50 text-green-700 border-green-200',
  failed: 'bg-red-50 text-red-700 border-red-200',
};

const statusLabels: Record<ReportStatus, string> = {
  pending: 'Pending',
  processing: 'Processing',
  completed: 'Completed',
  failed: 'Failed',
};

interface StatusBadgeProps {
  status: ReportStatus;
  progressStep?: string;
}

export default function StatusBadge({ status, progressStep }: StatusBadgeProps) {
  const label =
    status === 'processing' && progressStep
      ? progressStep
      : statusLabels[status];

  return (
    <span
      className={`inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full border ${statusStyles[status]}`}
    >
      {status === 'processing' && (
        <span className="w-1.5 h-1.5 rounded-full bg-blue-500 animate-pulse" />
      )}
      {label}
    </span>
  );
}
