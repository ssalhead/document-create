import axios from 'axios';
import type {
  DataSource,
  DataPreview,
  Template,
  Report,
  ReportVersion,
  SourceConfig,
  DataMapping,
} from '../types';

const api = axios.create({
  baseURL: '/api',
  headers: {
    'Content-Type': 'application/json',
  },
});

// ── Data Sources ──

export async function createSource(data: {
  name: string;
  description: string;
  source_type: string;
  config: SourceConfig;
}): Promise<DataSource> {
  const res = await api.post('/sources', data);
  return res.data;
}

export async function uploadSource(formData: FormData): Promise<DataSource> {
  const res = await api.post('/sources/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return res.data;
}

export async function listSources(): Promise<DataSource[]> {
  const res = await api.get('/sources');
  return Array.isArray(res.data) ? res.data : res.data.items ?? [];
}

export async function getSource(id: string): Promise<DataSource> {
  const res = await api.get(`/sources/${id}`);
  return res.data;
}

export async function updateSource(
  id: string,
  data: Partial<{ name: string; description: string; config: SourceConfig }>
): Promise<DataSource> {
  const res = await api.put(`/sources/${id}`, data);
  return res.data;
}

export async function deleteSource(id: string): Promise<void> {
  await api.delete(`/sources/${id}`);
}

export async function previewSource(id: string): Promise<DataPreview> {
  const res = await api.post(`/sources/${id}/preview`);
  return res.data;
}

// ── Templates ──

export async function uploadTemplate(formData: FormData): Promise<Template> {
  const res = await api.post('/templates', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return res.data;
}

export async function listTemplates(): Promise<Template[]> {
  const res = await api.get('/templates');
  return Array.isArray(res.data) ? res.data : res.data.items ?? [];
}

export async function getTemplate(id: string): Promise<Template> {
  const res = await api.get(`/templates/${id}`);
  return res.data;
}

export async function deleteTemplate(id: string): Promise<void> {
  await api.delete(`/templates/${id}`);
}

// ── Reports ──

export async function createReport(data: {
  name: string;
  template_id: string;
  source_ids: string[];
  data_mapping: DataMapping;
}): Promise<Report> {
  const res = await api.post('/reports', data);
  return res.data;
}

export async function listReports(params?: {
  page?: number;
  page_size?: number;
  status?: string;
}): Promise<{ items: Report[]; total: number }> {
  const res = await api.get('/reports', { params });
  if (Array.isArray(res.data)) {
    return { items: res.data, total: res.data.length };
  }
  return {
    items: res.data.items ?? [],
    total: res.data.total ?? 0,
  };
}

export async function getReport(id: string): Promise<Report> {
  const res = await api.get(`/reports/${id}`);
  return res.data;
}

export async function downloadReport(id: string): Promise<Blob> {
  const res = await api.get(`/reports/${id}/download`, {
    responseType: 'blob',
  });
  return res.data;
}

export async function regenerateReport(id: string): Promise<Report> {
  const res = await api.post(`/reports/${id}/regenerate`);
  return res.data;
}

export async function getReportVersions(id: string): Promise<ReportVersion[]> {
  const res = await api.get(`/reports/${id}/versions`);
  return Array.isArray(res.data) ? res.data : res.data.items ?? [];
}
