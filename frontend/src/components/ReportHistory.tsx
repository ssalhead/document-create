import { useState, useEffect, useCallback } from 'react';
import {
  Download,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  Clock,
  FileText,
  AlertCircle,
} from 'lucide-react';
import type { Report, ReportVersion } from '../types';
import * as api from '../services/api';
import StatusBadge from './ui/StatusBadge';
import Spinner from './ui/Spinner';
import EmptyState from './ui/EmptyState';

interface ReportHistoryProps {
  refreshTrigger: number;
}

export default function ReportHistory({ refreshTrigger }: ReportHistoryProps) {
  const [reports, setReports] = useState<Report[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  // Per-report state
  const [expandedVersions, setExpandedVersions] = useState<Record<string, boolean>>({});
  const [versions, setVersions] = useState<Record<string, ReportVersion[]>>({});
  const [loadingVersions, setLoadingVersions] = useState<Record<string, boolean>>({});
  const [regenerating, setRegenerating] = useState<Record<string, boolean>>({});
  const [downloading, setDownloading] = useState<Record<string, boolean>>({});

  const fetchReports = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listReports({ page, page_size: pageSize });
      setReports(data.items);
      setTotal(data.total);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => {
    fetchReports();
  }, [fetchReports, refreshTrigger]);

  // Auto-refresh for pending/processing reports
  useEffect(() => {
    const hasPending = reports.some(
      (r) => r.status === 'pending' || r.status === 'processing'
    );
    if (!hasPending) return;
    const interval = setInterval(fetchReports, 2000);
    return () => clearInterval(interval);
  }, [reports, fetchReports]);

  const handleDownload = async (report: Report) => {
    setDownloading((p) => ({ ...p, [report.id]: true }));
    try {
      const blob = await api.downloadReport(report.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = report.output_path
        ? report.output_path.split('/').pop() || `${report.name}.pdf`
        : `${report.name}.pdf`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch {
      alert('Download failed');
    } finally {
      setDownloading((p) => ({ ...p, [report.id]: false }));
    }
  };

  const handleRegenerate = async (report: Report) => {
    setRegenerating((p) => ({ ...p, [report.id]: true }));
    try {
      await api.regenerateReport(report.id);
      fetchReports();
    } catch {
      alert('Regeneration failed');
    } finally {
      setRegenerating((p) => ({ ...p, [report.id]: false }));
    }
  };

  const toggleVersions = async (reportId: string) => {
    const isExpanded = expandedVersions[reportId];
    setExpandedVersions((p) => ({ ...p, [reportId]: !isExpanded }));

    if (!isExpanded && !versions[reportId]) {
      setLoadingVersions((p) => ({ ...p, [reportId]: true }));
      try {
        const vList = await api.getReportVersions(reportId);
        setVersions((p) => ({ ...p, [reportId]: vList }));
      } catch {
        setVersions((p) => ({ ...p, [reportId]: [] }));
      } finally {
        setLoadingVersions((p) => ({ ...p, [reportId]: false }));
      }
    }
  };

  const formatDate = (dateStr: string) => {
    try {
      const d = new Date(dateStr);
      return d.toLocaleDateString('ko-KR', {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      });
    } catch {
      return dateStr;
    }
  };

  const totalPages = Math.ceil(total / pageSize);

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100">
        <h2 className="text-sm font-semibold text-gray-800">Report History</h2>
        <button
          onClick={fetchReports}
          disabled={loading}
          className="p-1.5 rounded-lg text-gray-400 hover:text-gray-600 hover:bg-gray-100 transition-colors disabled:opacity-50"
          title="Refresh"
        >
          <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
        </button>
      </div>

      {/* Report list */}
      <div className="flex-1 overflow-y-auto">
        {loading && reports.length === 0 ? (
          <div className="flex justify-center py-12">
            <Spinner />
          </div>
        ) : reports.length === 0 ? (
          <EmptyState
            icon={FileText}
            title="No Reports Yet"
            description="Generate your first report from the builder"
          />
        ) : (
          <div className="divide-y divide-gray-50">
            {reports.map((report) => (
              <div key={report.id} className="px-4 py-3 hover:bg-gray-50/50 transition-colors">
                <div className="flex items-start justify-between mb-1.5">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-gray-900 truncate">{report.name}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <StatusBadge status={report.status} progressStep={report.progress_step} />
                      <span className="text-xs text-gray-400 flex items-center gap-1">
                        <Clock size={10} />
                        {formatDate(report.created_at)}
                      </span>
                    </div>
                  </div>
                </div>

                {report.status === 'failed' && report.error_message && (
                  <div className="flex items-start gap-1.5 mt-2 text-xs text-red-600 bg-red-50 rounded-md px-2 py-1.5">
                    <AlertCircle size={12} className="mt-0.5 flex-shrink-0" />
                    <span className="truncate">{report.error_message}</span>
                  </div>
                )}

                {/* Actions */}
                <div className="flex items-center gap-1 mt-2">
                  {report.status === 'completed' && (
                    <button
                      onClick={() => handleDownload(report)}
                      disabled={downloading[report.id]}
                      className="flex items-center gap-1 text-xs font-medium text-primary-600 hover:text-primary-700 px-2 py-1 rounded-md hover:bg-primary-50 transition-colors disabled:opacity-50"
                    >
                      {downloading[report.id] ? (
                        <Spinner size="sm" />
                      ) : (
                        <Download size={12} />
                      )}
                      Download
                    </button>
                  )}
                  <button
                    onClick={() => handleRegenerate(report)}
                    disabled={
                      regenerating[report.id] || report.status === 'processing'
                    }
                    className="flex items-center gap-1 text-xs font-medium text-gray-500 hover:text-gray-700 px-2 py-1 rounded-md hover:bg-gray-100 transition-colors disabled:opacity-50"
                  >
                    {regenerating[report.id] ? (
                      <Spinner size="sm" />
                    ) : (
                      <RefreshCw size={12} />
                    )}
                    Regenerate
                  </button>
                  <button
                    onClick={() => toggleVersions(report.id)}
                    className="flex items-center gap-1 text-xs font-medium text-gray-400 hover:text-gray-600 px-2 py-1 rounded-md hover:bg-gray-100 transition-colors ml-auto"
                  >
                    {expandedVersions[report.id] ? (
                      <ChevronUp size={12} />
                    ) : (
                      <ChevronDown size={12} />
                    )}
                    Versions
                  </button>
                </div>

                {/* Version history */}
                {expandedVersions[report.id] && (
                  <div className="mt-2 ml-2 border-l-2 border-gray-100 pl-3 space-y-1.5">
                    {loadingVersions[report.id] ? (
                      <Spinner size="sm" />
                    ) : (versions[report.id] ?? []).length === 0 ? (
                      <p className="text-xs text-gray-400">No version history</p>
                    ) : (
                      (versions[report.id] ?? []).map((v) => (
                        <div
                          key={v.id}
                          className="flex items-center gap-2 text-xs text-gray-500"
                        >
                          <span className="font-mono text-gray-400">v{v.version}</span>
                          <StatusBadge status={v.status} />
                          <span className="text-gray-400">{formatDate(v.created_at)}</span>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between px-4 py-2 border-t border-gray-100 text-xs text-gray-500">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex gap-1">
            <button
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page <= 1}
              className="px-2 py-1 rounded hover:bg-gray-100 disabled:opacity-30"
            >
              Prev
            </button>
            <button
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              disabled={page >= totalPages}
              className="px-2 py-1 rounded hover:bg-gray-100 disabled:opacity-30"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
