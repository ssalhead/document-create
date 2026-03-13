import { useState, useEffect, useCallback, useRef } from 'react';
import {
  Plus,
  Database,
  Globe,
  FileText,
  Code,
  Eye,
  Pencil,
  Trash2,
  Upload,
  X,
  ChevronDown,
  FolderInput,
} from 'lucide-react';
import type { DataSource, SourceType, DataPreview, SourceConfig } from '../types';
import * as api from '../services/api';
import Modal from './ui/Modal';
import SourceTypeBadge from './ui/SourceTypeBadge';
import Spinner from './ui/Spinner';
import EmptyState from './ui/EmptyState';

interface SourcePanelProps {
  sources: DataSource[];
  onSourcesChange: () => void;
  selectedSourceIds: string[];
  onToggleSource: (id: string) => void;
}

const sourceTypeOptions: { type: SourceType; label: string; icon: typeof Database }[] = [
  { type: 'database', label: 'SQL Database', icon: Database },
  { type: 'api', label: 'REST API', icon: Code },
  { type: 'scraping', label: 'Website Scraping', icon: Globe },
  { type: 'file', label: 'File Upload', icon: FileText },
];

export default function SourcePanel({
  sources,
  onSourcesChange,
  selectedSourceIds,
  onToggleSource,
}: SourcePanelProps) {
  const [showAddMenu, setShowAddMenu] = useState(false);
  const [modalType, setModalType] = useState<SourceType | null>(null);
  const [editingSource, setEditingSource] = useState<DataSource | null>(null);
  const [previewData, setPreviewData] = useState<DataPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewSourceName, setPreviewSourceName] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState<string | null>(null);

  // Form state
  const [formName, setFormName] = useState('');
  const [formDesc, setFormDesc] = useState('');
  const [formConfig, setFormConfig] = useState<SourceConfig>({});
  const [formFile, setFormFile] = useState<File | null>(null);

  const addMenuRef = useRef<HTMLDivElement>(null);

  // Close add menu on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (addMenuRef.current && !addMenuRef.current.contains(e.target as Node)) {
        setShowAddMenu(false);
      }
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const resetForm = useCallback(() => {
    setFormName('');
    setFormDesc('');
    setFormConfig({});
    setFormFile(null);
    setError('');
  }, []);

  const openAddModal = (type: SourceType) => {
    setShowAddMenu(false);
    setEditingSource(null);
    resetForm();
    setModalType(type);
  };

  const openEditModal = (source: DataSource) => {
    setEditingSource(source);
    setFormName(source.name);
    setFormDesc(source.description);
    setFormConfig(source.config || {});
    setModalType(source.source_type);
  };

  const handleSave = async () => {
    if (!formName.trim()) {
      setError('Name is required');
      return;
    }
    setSaving(true);
    setError('');
    try {
      if (modalType === 'file' && !editingSource) {
        if (!formFile) {
          setError('Please select a file');
          setSaving(false);
          return;
        }
        const fd = new FormData();
        fd.append('name', formName);
        fd.append('description', formDesc);
        fd.append('file', formFile);
        await api.uploadSource(fd);
      } else if (editingSource) {
        await api.updateSource(editingSource.id, {
          name: formName,
          description: formDesc,
          config: formConfig,
        });
      } else {
        await api.createSource({
          name: formName,
          description: formDesc,
          source_type: modalType!,
          config: formConfig,
        });
      }
      setModalType(null);
      resetForm();
      onSourcesChange();
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : 'Failed to save source';
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this data source?')) return;
    setDeleting(id);
    try {
      await api.deleteSource(id);
      onSourcesChange();
    } catch {
      // ignore
    } finally {
      setDeleting(null);
    }
  };

  const handlePreview = async (source: DataSource) => {
    setPreviewLoading(true);
    setPreviewSourceName(source.name);
    setPreviewData(null);
    try {
      const data = await api.previewSource(source.id);
      setPreviewData(data);
    } catch {
      setPreviewData({ columns: [], rows: [], total_rows: 0 });
    } finally {
      setPreviewLoading(false);
    }
  };

  // File drag-and-drop
  const [dragging, setDragging] = useState(false);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      setFormFile(file);
    }
  };

  const renderConfigFields = () => {
    switch (modalType) {
      case 'database':
        return (
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">DB Type</label>
              <select
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
                value={(formConfig.db_type as string) || 'postgresql'}
                onChange={(e) => setFormConfig({ ...formConfig, db_type: e.target.value })}
              >
                <option value="postgresql">PostgreSQL</option>
                <option value="mysql">MySQL</option>
                <option value="sqlite">SQLite</option>
                <option value="mssql">MS SQL Server</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-gray-600 mb-1">Host</label>
                <input
                  type="text"
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                  placeholder="localhost"
                  value={(formConfig.host as string) || ''}
                  onChange={(e) => setFormConfig({ ...formConfig, host: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-600 mb-1">Port</label>
                <input
                  type="number"
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                  placeholder="5432"
                  value={(formConfig.port as number) || ''}
                  onChange={(e) =>
                    setFormConfig({ ...formConfig, port: parseInt(e.target.value) || undefined })
                  }
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">Database</label>
              <input
                type="text"
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder="mydb"
                value={(formConfig.database as string) || ''}
                onChange={(e) => setFormConfig({ ...formConfig, database: e.target.value })}
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-gray-600 mb-1">Username</label>
                <input
                  type="text"
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                  value={(formConfig.username as string) || ''}
                  onChange={(e) => setFormConfig({ ...formConfig, username: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-600 mb-1">Password</label>
                <input
                  type="password"
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                  value={(formConfig.password as string) || ''}
                  onChange={(e) => setFormConfig({ ...formConfig, password: e.target.value })}
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">SQL Query</label>
              <textarea
                rows={3}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder="SELECT * FROM table_name LIMIT 100"
                value={(formConfig.query as string) || ''}
                onChange={(e) => setFormConfig({ ...formConfig, query: e.target.value })}
              />
            </div>
          </div>
        );
      case 'api':
        return (
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">URL</label>
              <input
                type="url"
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder="https://api.example.com/data"
                value={(formConfig.url as string) || ''}
                onChange={(e) => setFormConfig({ ...formConfig, url: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">Method</label>
              <select
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                value={(formConfig.method as string) || 'GET'}
                onChange={(e) => setFormConfig({ ...formConfig, method: e.target.value })}
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">
                Headers (JSON)
              </label>
              <textarea
                rows={2}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder='{"Authorization": "Bearer token"}'
                value={
                  formConfig.headers ? JSON.stringify(formConfig.headers, null, 2) : ''
                }
                onChange={(e) => {
                  try {
                    setFormConfig({ ...formConfig, headers: JSON.parse(e.target.value) });
                  } catch {
                    // allow partial editing
                  }
                }}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">
                Request Body (JSON, for POST)
              </label>
              <textarea
                rows={3}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder='{}'
                value={(formConfig.body as string) || ''}
                onChange={(e) => setFormConfig({ ...formConfig, body: e.target.value })}
              />
            </div>
          </div>
        );
      case 'scraping':
        return (
          <div className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">URL</label>
              <input
                type="url"
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder="https://example.com/data"
                value={(formConfig.url as string) || ''}
                onChange={(e) => setFormConfig({ ...formConfig, url: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">
                CSS Selectors (JSON: field -&gt; selector)
              </label>
              <textarea
                rows={4}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder='{"title": "h1.title", "price": ".price-value"}'
                value={
                  formConfig.selectors ? JSON.stringify(formConfig.selectors, null, 2) : ''
                }
                onChange={(e) => {
                  try {
                    setFormConfig({ ...formConfig, selectors: JSON.parse(e.target.value) });
                  } catch {
                    // allow partial editing
                  }
                }}
              />
            </div>
          </div>
        );
      case 'file':
        return (
          <div className="space-y-3">
            {editingSource ? (
              <p className="text-xs text-gray-500">
                File cannot be changed during editing. Delete and re-upload to change the file.
              </p>
            ) : (
              <div
                className={`border-2 border-dashed rounded-xl p-6 text-center transition-colors ${
                  dragging
                    ? 'border-primary-400 bg-primary-50'
                    : 'border-gray-200 hover:border-gray-300'
                }`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
              >
                <Upload className="mx-auto mb-2 text-gray-400" size={24} />
                <p className="text-sm text-gray-600 mb-1">
                  Drag & drop a file here, or{' '}
                  <label className="text-primary-600 cursor-pointer hover:underline">
                    browse
                    <input
                      type="file"
                      className="hidden"
                      accept=".csv,.xlsx,.xls,.json,.xml,.txt"
                      onChange={(e) => setFormFile(e.target.files?.[0] || null)}
                    />
                  </label>
                </p>
                <p className="text-xs text-gray-400">CSV, Excel, JSON, XML, TXT</p>
                {formFile && (
                  <div className="mt-3 flex items-center justify-center gap-2 text-sm text-gray-700">
                    <FileText size={14} />
                    <span>{formFile.name}</span>
                    <button onClick={() => setFormFile(null)} className="text-gray-400 hover:text-red-500">
                      <X size={14} />
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      default:
        return null;
    }
  };

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100">
        <h2 className="text-sm font-semibold text-gray-800">Data Sources</h2>
        <div className="relative" ref={addMenuRef}>
          <button
            onClick={() => setShowAddMenu(!showAddMenu)}
            className="flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded-lg bg-primary-600 text-white hover:bg-primary-700 transition-colors"
          >
            <Plus size={14} />
            Add Source
            <ChevronDown size={12} />
          </button>
          {showAddMenu && (
            <div className="absolute right-0 mt-1 w-48 bg-white rounded-lg shadow-lg border border-gray-100 py-1 z-10">
              {sourceTypeOptions.map((opt) => {
                const Icon = opt.icon;
                return (
                  <button
                    key={opt.type}
                    onClick={() => openAddModal(opt.type)}
                    className="flex items-center gap-2 w-full px-3 py-2 text-sm text-gray-700 hover:bg-gray-50 transition-colors"
                  >
                    <Icon size={16} className="text-gray-400" />
                    {opt.label}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Source list */}
      <div className="flex-1 overflow-y-auto">
        {sources.length === 0 ? (
          <EmptyState
            icon={FolderInput}
            title="No Data Sources"
            description="Add a data source to start building reports"
            action={
              <button
                onClick={() => setShowAddMenu(true)}
                className="text-xs font-medium text-primary-600 hover:text-primary-700"
              >
                + Add your first source
              </button>
            }
          />
        ) : (
          <div className="divide-y divide-gray-50">
            {sources.map((source) => (
              <div
                key={source.id}
                className={`group px-4 py-3 hover:bg-gray-50 transition-colors cursor-pointer ${
                  selectedSourceIds.includes(source.id) ? 'bg-primary-50 border-l-2 border-l-primary-500' : ''
                }`}
                onClick={() => onToggleSource(source.id)}
              >
                <div className="flex items-start justify-between">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <input
                        type="checkbox"
                        checked={selectedSourceIds.includes(source.id)}
                        onChange={() => onToggleSource(source.id)}
                        onClick={(e) => e.stopPropagation()}
                        className="rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                      />
                      <span className="text-sm font-medium text-gray-900 truncate">
                        {source.name}
                      </span>
                    </div>
                    {source.description && (
                      <p className="text-xs text-gray-500 truncate ml-6 mb-1.5">
                        {source.description}
                      </p>
                    )}
                    <div className="ml-6">
                      <SourceTypeBadge type={source.source_type} />
                    </div>
                  </div>
                  <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity ml-2">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handlePreview(source);
                      }}
                      className="p-1.5 rounded-md text-gray-400 hover:text-primary-600 hover:bg-primary-50 transition-colors"
                      title="Preview data"
                    >
                      <Eye size={14} />
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        openEditModal(source);
                      }}
                      className="p-1.5 rounded-md text-gray-400 hover:text-amber-600 hover:bg-amber-50 transition-colors"
                      title="Edit"
                    >
                      <Pencil size={14} />
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDelete(source.id);
                      }}
                      disabled={deleting === source.id}
                      className="p-1.5 rounded-md text-gray-400 hover:text-red-600 hover:bg-red-50 transition-colors disabled:opacity-50"
                      title="Delete"
                    >
                      {deleting === source.id ? <Spinner size="sm" /> : <Trash2 size={14} />}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Add/Edit Modal */}
      <Modal
        open={modalType !== null}
        onClose={() => {
          setModalType(null);
          resetForm();
        }}
        title={editingSource ? `Edit Source` : `Add ${sourceTypeOptions.find((o) => o.type === modalType)?.label ?? 'Source'}`}
        size="md"
      >
        <div className="space-y-4">
          {error && (
            <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
              {error}
            </div>
          )}
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Name *</label>
            <input
              type="text"
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="My data source"
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Description</label>
            <input
              type="text"
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="Optional description"
              value={formDesc}
              onChange={(e) => setFormDesc(e.target.value)}
            />
          </div>
          {renderConfigFields()}
          <div className="flex justify-end gap-2 pt-2">
            <button
              onClick={() => {
                setModalType(null);
                resetForm();
              }}
              className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800 rounded-lg hover:bg-gray-100 transition-colors"
            >
              Cancel
            </button>
            <button
              onClick={handleSave}
              disabled={saving}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 transition-colors"
            >
              {saving && <Spinner size="sm" className="text-white" />}
              {editingSource ? 'Update' : 'Create'}
            </button>
          </div>
        </div>
      </Modal>

      {/* Preview Modal */}
      <Modal
        open={previewLoading || previewData !== null}
        onClose={() => {
          setPreviewData(null);
          setPreviewLoading(false);
        }}
        title={`Preview: ${previewSourceName}`}
        size="xl"
      >
        {previewLoading ? (
          <div className="flex items-center justify-center py-12">
            <Spinner size="lg" />
          </div>
        ) : previewData ? (
          <div>
            <p className="text-xs text-gray-500 mb-3">
              Showing {previewData.rows.length} of {previewData.total_rows} rows
            </p>
            {previewData.columns.length > 0 ? (
              <div className="overflow-x-auto border border-gray-200 rounded-lg">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="bg-gray-50">
                      {previewData.columns.map((col) => (
                        <th
                          key={col}
                          className="px-3 py-2 text-left text-xs font-medium text-gray-600 whitespace-nowrap"
                        >
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {previewData.rows.map((row, i) => (
                      <tr key={i} className="hover:bg-gray-50">
                        {previewData.columns.map((col) => (
                          <td
                            key={col}
                            className="px-3 py-2 text-xs text-gray-700 whitespace-nowrap max-w-[200px] truncate"
                          >
                            {String(row[col] ?? '')}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-sm text-gray-500 text-center py-8">No data available for preview</p>
            )}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
