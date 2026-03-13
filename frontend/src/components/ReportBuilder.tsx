import { useState, useEffect, useCallback } from 'react';
import {
  FileUp,
  Trash2,
  ChevronRight,
  Sparkles,
  LayoutTemplate,
  ArrowRight,
  Link,
  AlertCircle,
  CheckCircle2,
} from 'lucide-react';
import type { DataSource, Template, DataMapping, DataPreview } from '../types';
import * as api from '../services/api';
import Modal from './ui/Modal';
import Spinner from './ui/Spinner';
import EmptyState from './ui/EmptyState';

interface ReportBuilderProps {
  sources: DataSource[];
  selectedSourceIds: string[];
  onReportCreated: () => void;
}

export default function ReportBuilder({
  sources,
  selectedSourceIds,
  onReportCreated,
}: ReportBuilderProps) {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [loadingTemplates, setLoadingTemplates] = useState(false);
  const [selectedTemplate, setSelectedTemplate] = useState<Template | null>(null);
  const [dataMapping, setDataMapping] = useState<DataMapping>({});
  const [reportName, setReportName] = useState('');
  const [generating, setGenerating] = useState(false);
  const [generationResult, setGenerationResult] = useState<'success' | 'error' | null>(null);
  const [generationError, setGenerationError] = useState('');

  // Template upload
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [uploadName, setUploadName] = useState('');
  const [uploadDesc, setUploadDesc] = useState('');
  const [uploadSchema, setUploadSchema] = useState('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');

  // Source field previews (cached)
  const [sourceFields, setSourceFields] = useState<Record<string, string[]>>({});
  const [loadingFields, setLoadingFields] = useState(false);

  const fetchTemplates = useCallback(async () => {
    setLoadingTemplates(true);
    try {
      const data = await api.listTemplates();
      setTemplates(data);
    } catch {
      // ignore
    } finally {
      setLoadingTemplates(false);
    }
  }, []);

  useEffect(() => {
    fetchTemplates();
  }, [fetchTemplates]);

  // Load fields from selected sources
  useEffect(() => {
    const loadFields = async () => {
      if (selectedSourceIds.length === 0) return;
      setLoadingFields(true);
      const newFields: Record<string, string[]> = {};
      for (const id of selectedSourceIds) {
        if (sourceFields[id]) {
          newFields[id] = sourceFields[id];
          continue;
        }
        try {
          const preview: DataPreview = await api.previewSource(id);
          newFields[id] = preview.columns;
        } catch {
          newFields[id] = [];
        }
      }
      setSourceFields((prev) => ({ ...prev, ...newFields }));
      setLoadingFields(false);
    };
    loadFields();
  }, [selectedSourceIds]);

  const getTemplateFields = (): string[] => {
    if (!selectedTemplate) return [];
    try {
      const schema =
        typeof selectedTemplate.schema_def === 'string'
          ? JSON.parse(selectedTemplate.schema_def)
          : selectedTemplate.schema_def;
      if (schema && typeof schema === 'object') {
        // Accept { fields: [...] } or { field1: type, field2: type }
        if (Array.isArray(schema.fields)) return schema.fields;
        if (Array.isArray(schema)) return schema;
        return Object.keys(schema);
      }
    } catch {
      // ignore
    }
    return [];
  };

  const templateFields = getTemplateFields();
  const selectedSources = sources.filter((s) => selectedSourceIds.includes(s.id));

  const allSourceFieldOptions = selectedSources.flatMap((s) => {
    const fields = sourceFields[s.id] || [];
    return fields.map((f) => ({ source_id: s.id, source_field: f, label: `${s.name} > ${f}` }));
  });

  const handleUploadTemplate = async () => {
    if (!uploadName.trim() || !uploadFile) {
      setUploadError('Name and file are required');
      return;
    }
    setUploading(true);
    setUploadError('');
    try {
      const fd = new FormData();
      fd.append('name', uploadName);
      fd.append('description', uploadDesc);
      fd.append('schema_def', uploadSchema || '{}');
      fd.append('file', uploadFile);
      await api.uploadTemplate(fd);
      setShowUploadModal(false);
      setUploadName('');
      setUploadDesc('');
      setUploadSchema('');
      setUploadFile(null);
      fetchTemplates();
    } catch (err: unknown) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteTemplate = async (id: string) => {
    if (!confirm('Delete this template?')) return;
    try {
      await api.deleteTemplate(id);
      if (selectedTemplate?.id === id) setSelectedTemplate(null);
      fetchTemplates();
    } catch {
      // ignore
    }
  };

  const handleGenerate = async () => {
    if (!selectedTemplate || !reportName.trim()) return;
    setGenerating(true);
    setGenerationResult(null);
    setGenerationError('');
    try {
      await api.createReport({
        name: reportName,
        template_id: selectedTemplate.id,
        source_ids: selectedSourceIds,
        data_mapping: dataMapping,
      });
      setGenerationResult('success');
      setReportName('');
      setDataMapping({});
      onReportCreated();
    } catch (err: unknown) {
      setGenerationResult('error');
      setGenerationError(err instanceof Error ? err.message : 'Generation failed');
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-3 border-b border-gray-100">
        <h2 className="text-sm font-semibold text-gray-800">Report Builder</h2>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-6">
        {/* Step 1: Select Template */}
        <section>
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <span className="w-6 h-6 rounded-full bg-primary-100 text-primary-700 text-xs font-bold flex items-center justify-center">
                1
              </span>
              <h3 className="text-sm font-medium text-gray-800">Select Template</h3>
            </div>
            <button
              onClick={() => setShowUploadModal(true)}
              className="flex items-center gap-1 text-xs font-medium text-primary-600 hover:text-primary-700 transition-colors"
            >
              <FileUp size={14} />
              Upload Template
            </button>
          </div>

          {loadingTemplates ? (
            <div className="flex justify-center py-6">
              <Spinner />
            </div>
          ) : templates.length === 0 ? (
            <EmptyState
              icon={LayoutTemplate}
              title="No Templates"
              description="Upload a template to get started"
              action={
                <button
                  onClick={() => setShowUploadModal(true)}
                  className="text-xs font-medium text-primary-600 hover:text-primary-700"
                >
                  + Upload template
                </button>
              }
            />
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {templates.map((t) => (
                <div
                  key={t.id}
                  onClick={() => setSelectedTemplate(t)}
                  className={`relative group border rounded-xl p-3 cursor-pointer transition-all ${
                    selectedTemplate?.id === t.id
                      ? 'border-primary-400 bg-primary-50 ring-1 ring-primary-200'
                      : 'border-gray-200 hover:border-gray-300 hover:shadow-sm'
                  }`}
                >
                  <div className="flex items-start justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-gray-900 truncate">{t.name}</p>
                      {t.description && (
                        <p className="text-xs text-gray-500 mt-0.5 truncate">{t.description}</p>
                      )}
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeleteTemplate(t.id);
                      }}
                      className="p-1 rounded text-gray-300 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-all"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                  {selectedTemplate?.id === t.id && (
                    <CheckCircle2
                      size={16}
                      className="absolute top-2 right-2 text-primary-500"
                    />
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Step 2: Map Data */}
        <section>
          <div className="flex items-center gap-2 mb-3">
            <span className="w-6 h-6 rounded-full bg-primary-100 text-primary-700 text-xs font-bold flex items-center justify-center">
              2
            </span>
            <h3 className="text-sm font-medium text-gray-800">Map Data Fields</h3>
          </div>

          {!selectedTemplate ? (
            <p className="text-xs text-gray-400 pl-8">Select a template first</p>
          ) : selectedSourceIds.length === 0 ? (
            <div className="pl-8 flex items-center gap-2 text-xs text-amber-600 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              <AlertCircle size={14} />
              Select data sources from the left panel
            </div>
          ) : loadingFields ? (
            <div className="flex justify-center py-4">
              <Spinner />
            </div>
          ) : templateFields.length === 0 ? (
            <p className="text-xs text-gray-400 pl-8">
              No template fields defined. The report will use all source data.
            </p>
          ) : (
            <div className="space-y-2 pl-8">
              {templateFields.map((field) => {
                const current = dataMapping[field];
                const currentValue = current
                  ? `${current.source_id}::${current.source_field}`
                  : '';
                return (
                  <div key={field} className="flex items-center gap-2">
                    <span className="text-xs font-mono bg-gray-100 text-gray-700 px-2 py-1 rounded min-w-[100px]">
                      {field}
                    </span>
                    <ArrowRight size={14} className="text-gray-300 flex-shrink-0" />
                    <select
                      className="flex-1 border border-gray-200 rounded-lg px-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-primary-500"
                      value={currentValue}
                      onChange={(e) => {
                        const val = e.target.value;
                        if (!val) {
                          const next = { ...dataMapping };
                          delete next[field];
                          setDataMapping(next);
                        } else {
                          const [sid, sfield] = val.split('::');
                          setDataMapping({
                            ...dataMapping,
                            [field]: { source_id: sid, source_field: sfield },
                          });
                        }
                      }}
                    >
                      <option value="">-- Select field --</option>
                      {allSourceFieldOptions.map((opt) => (
                        <option
                          key={`${opt.source_id}::${opt.source_field}`}
                          value={`${opt.source_id}::${opt.source_field}`}
                        >
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Step 3: Generate */}
        <section>
          <div className="flex items-center gap-2 mb-3">
            <span className="w-6 h-6 rounded-full bg-primary-100 text-primary-700 text-xs font-bold flex items-center justify-center">
              3
            </span>
            <h3 className="text-sm font-medium text-gray-800">Generate Report</h3>
          </div>

          <div className="pl-8 space-y-3">
            <div>
              <label className="block text-xs font-medium text-gray-600 mb-1">Report Name *</label>
              <input
                type="text"
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                placeholder="Q4 Sales Report"
                value={reportName}
                onChange={(e) => setReportName(e.target.value)}
              />
            </div>

            {/* Summary */}
            <div className="bg-gray-50 rounded-lg p-3 text-xs text-gray-600 space-y-1">
              <div className="flex items-center gap-2">
                <Link size={12} />
                <span>
                  Template:{' '}
                  <strong>{selectedTemplate?.name ?? 'Not selected'}</strong>
                </span>
              </div>
              <div className="flex items-center gap-2">
                <ChevronRight size={12} />
                <span>
                  Sources:{' '}
                  <strong>
                    {selectedSources.length > 0
                      ? selectedSources.map((s) => s.name).join(', ')
                      : 'None selected'}
                  </strong>
                </span>
              </div>
              <div className="flex items-center gap-2">
                <ChevronRight size={12} />
                <span>
                  Mapped fields:{' '}
                  <strong>{Object.keys(dataMapping).length}</strong>
                  {templateFields.length > 0 && ` / ${templateFields.length}`}
                </span>
              </div>
            </div>

            <button
              onClick={handleGenerate}
              disabled={generating || !selectedTemplate || !reportName.trim()}
              className="w-full flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {generating ? (
                <>
                  <Spinner size="sm" className="text-white" />
                  Generating...
                </>
              ) : (
                <>
                  <Sparkles size={16} />
                  Generate Report
                </>
              )}
            </button>

            {generationResult === 'success' && (
              <div className="flex items-center gap-2 text-sm text-green-700 bg-green-50 border border-green-200 rounded-lg px-3 py-2">
                <CheckCircle2 size={16} />
                Report created successfully! Check the History panel.
              </div>
            )}
            {generationResult === 'error' && (
              <div className="flex items-center gap-2 text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                <AlertCircle size={16} />
                {generationError || 'Failed to generate report'}
              </div>
            )}
          </div>
        </section>
      </div>

      {/* Template Upload Modal */}
      <Modal
        open={showUploadModal}
        onClose={() => {
          setShowUploadModal(false);
          setUploadError('');
        }}
        title="Upload Template"
        size="md"
      >
        <div className="space-y-4">
          {uploadError && (
            <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
              {uploadError}
            </div>
          )}
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Name *</label>
            <input
              type="text"
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="Monthly Report Template"
              value={uploadName}
              onChange={(e) => setUploadName(e.target.value)}
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">Description</label>
            <input
              type="text"
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="Optional description"
              value={uploadDesc}
              onChange={(e) => setUploadDesc(e.target.value)}
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">
              Schema Definition (JSON)
            </label>
            <textarea
              rows={4}
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder='{"fields": ["title", "date", "amount", "category"]}'
              value={uploadSchema}
              onChange={(e) => setUploadSchema(e.target.value)}
            />
            <p className="text-xs text-gray-400 mt-1">
              Define template variable fields that can be mapped to data sources
            </p>
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">
              Template File *
            </label>
            <div className="border-2 border-dashed border-gray-200 rounded-xl p-4 text-center hover:border-gray-300 transition-colors">
              <label className="cursor-pointer">
                <FileUp className="mx-auto mb-1 text-gray-400" size={20} />
                <p className="text-sm text-gray-600">
                  {uploadFile ? uploadFile.name : 'Click to select file'}
                </p>
                <p className="text-xs text-gray-400">DOCX, XLSX, HTML, etc.</p>
                <input
                  type="file"
                  className="hidden"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                />
              </label>
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button
              onClick={() => {
                setShowUploadModal(false);
                setUploadError('');
              }}
              className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800 rounded-lg hover:bg-gray-100 transition-colors"
            >
              Cancel
            </button>
            <button
              onClick={handleUploadTemplate}
              disabled={uploading}
              className="flex items-center gap-2 px-4 py-2 text-sm font-medium bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 transition-colors"
            >
              {uploading && <Spinner size="sm" className="text-white" />}
              Upload
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
