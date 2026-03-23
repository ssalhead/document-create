// Data Source types
export type SourceType = 'database' | 'api' | 'scraping' | 'file';

export interface SourceConfig {
  // Database
  db_type?: string;
  host?: string;
  port?: number;
  database?: string;
  username?: string;
  password?: string;
  query?: string;
  // API
  url?: string;
  method?: string;
  headers?: Record<string, string>;
  body?: string;
  // Scraping
  selectors?: Record<string, string>;
  // Generic
  [key: string]: unknown;
}

export interface DataSource {
  id: string;
  name: string;
  description: string;
  source_type: SourceType;
  config: SourceConfig;
  created_at: string;
  updated_at: string;
  file_path?: string;
}

export interface DataPreview {
  columns: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
}

// Template types
export interface Template {
  id: string;
  name: string;
  description: string;
  schema_def: Record<string, unknown> | string;
  style_analysis?: Record<string, unknown> | null;
  file_path: string;
  created_at: string;
}

// Report types
export type ReportStatus = 'pending' | 'processing' | 'completed' | 'failed';

export interface DataMapping {
  [templateField: string]: {
    source_id: string;
    source_field: string;
  };
}

export interface Report {
  id: string;
  name: string;
  template_id: string;
  source_ids: string[];
  data_mapping: DataMapping;
  prompt?: string;
  status: ReportStatus;
  progress_step?: string;
  output_path?: string;
  error_message?: string;
  created_at: string;
  updated_at: string;
}

export interface ReportVersion {
  id: string;
  report_id: string;
  version: number;
  status: ReportStatus;
  progress_step?: string;
  output_path?: string;
  created_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
