/**
 * 领域模型契约（snake_case，遵循 docs/DATA-CONTRACT.md v0.1）。
 * 文档未定义、但界面必需的字段以扩展形式保留，并在 README / 字段变更记录中标注。
 */

export type ProcessingStatus =
  | 'queued'
  | 'processing'
  | 'completed'
  | 'partial'
  | 'failed';

export type ReviewStatus = 'pending' | 'confirmed' | 'needs_review';

/** 共享错误对象（DATA-CONTRACT §10）；QARecord.error 仅在 failed 时非空。 */
export interface ErrorInfo {
  code: string;
  message: string;
  details?: Record<string, unknown> | null;
  retryable: boolean;
}

export interface ProjectBox {
  id: string;
  schema_version: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  /** 扩展：盒内资源 ID 列表，供首页统计与校验使用。 */
  paper_ids: string[];
  dataset_ids: string[];
  analysis_ids: string[];
}

export type Box = ProjectBox;

export type PaperSourceType = 'pdf_upload' | 'pasted_text' | 'doi' | 'url';

export interface PaperPage {
  page_number: number;
  paragraphs: string[];
}

export interface PaperFailure {
  code: string;
  message: string;
}

export interface Paper {
  id: string;
  schema_version: string;
  box_id: string;
  title: string | null;
  authors: string[];
  year: number | null;
  abstract: string | null;
  language: string | null;
  source_type: PaperSourceType;
  source_url: string | null;
  doi: string | null;
  file_name: string | null;
  file_size_bytes: number | null;
  file_ref: string | null;
  processing_status: ProcessingStatus;
  warnings: string[];
  /** 扩展：解析失败原因，界面用于展示「正文未完整解析」细条。 */
  error: PaperFailure | null;
  /** 扩展：解析后的页段落结构，阅读器依赖。 */
  pages: PaperPage[];
  created_at: string;
  updated_at: string;
}

export type TranslationStatus = 'pending' | 'translated' | 'failed';

export interface TranslationSegment {
  id: string;
  paper_id: string;
  page_number: number;
  paragraph_index: number;
  original_text: string;
  translated_text: string;
  status: TranslationStatus;
}

export interface EvidenceSpan {
  id: string;
  schema_version: string;
  box_id: string;
  paper_id: string;
  section: string | null;
  page_start: number | null;
  page_end: number | null;
  paragraph_index: number | null;
  text: string;
  translated_text: string | null;
  language: string | null;
  created_at: string;
}

/** 兼容旧命名，语义等同于 EvidenceSpan。 */
export type Evidence = EvidenceSpan;

export interface StructuredValue {
  name: string;
  raw_value: string | null;
  normalized_value: number | string | null;
  normalized_unit: string | null;
  unit: string | null;
  evidence_ids: string[];
  review_status: ReviewStatus;
}

export type VariableRole = 'independent' | 'dependent' | 'control' | 'other';

export type VariableDataType = 'number' | 'category' | 'datetime' | 'text';

export interface Variable extends StructuredValue {
  role: VariableRole;
  data_type: VariableDataType | null;
}

export interface ExperimentInfo {
  id: string;
  schema_version: string;
  box_id: string;
  paper_id: string | null;
  name: string | null;
  research_object: string | null;
  materials: StructuredValue[];
  methods: StructuredValue[];
  variables: Variable[];
  conditions: StructuredValue[];
  results: StructuredValue[];
  limitations: string[];
  evidence_ids: string[];
  review_status: ReviewStatus;
  created_at: string;
  updated_at: string;
}

export type DatasetFormat = 'csv';

export type DatasetColumnType =
  | 'number'
  | 'category'
  | 'datetime'
  | 'text'
  | 'mixed';

export type DatasetColumnRole =
  | 'independent'
  | 'dependent'
  | 'condition'
  | 'identifier'
  | 'other'
  | 'unknown';

export interface DatasetColumn {
  name: string;
  display_name: string;
  data_type: DatasetColumnType;
  unit: string | null;
  role: DatasetColumnRole;
  missing_count: number;
  review_status: ReviewStatus;
}

export interface Dataset {
  id: string;
  schema_version: string;
  box_id: string;
  name: string;
  file_name: string;
  file_size_bytes: number;
  format: DatasetFormat;
  encoding: string | null;
  delimiter: string | null;
  row_count: number | null;
  column_count: number | null;
  columns: DatasetColumn[];
  preview_rows: Array<Record<string, string | number | null>>;
  data_ref: string | null;
  processing_status: ProcessingStatus;
  warnings: string[];
  /** 扩展：解析失败原因（failed 时非空），供数据集页错误卡展示。 */
  error?: ErrorInfo | null;
  /** 后端返回结构化摘要对象；界面优先展示 summary_text。 */
  summary: string | Record<string, unknown> | null;
  summary_text?: string | null;
  created_at: string;
  updated_at: string;
}

export type VariableMappingStatus = 'pending' | 'confirmed' | 'needs_review';

export type ConversionOperator = 'add' | 'multiply';

export interface VariableMapping {
  id: string;
  box_id: string;
  dataset_id: string;
  column_name: string;
  standard_name: string;
  dataset_unit: string | null;
  paper_variable_name: string;
  paper_unit: string | null;
  paper_id: string;
  /** 后端分析角色：x / y / group / value；旧映射缺省时按 value 处理。 */
  role?: 'x' | 'y' | 'group' | 'value' | null;
  data_type?: DatasetColumnType | null;
  /** 扩展：置信度，用于排序与展示。 */
  confidence: number;
  review_status: VariableMappingStatus;
  /** P12 单位换算扩展；B 确认前按可选字段前向兼容。 */
  conversion_factor?: number | null;
  conversion_operator?: ConversionOperator | null;
  conversion_confirmed_by_user?: boolean;
  conversion_marked_incomparable?: boolean;
}

export type CompatibilityLevel =
  | 'comparable'
  | 'needs_confirmation'
  | 'not_comparable';

export type CompatibilityDimension =
  | 'meaning'
  | 'unit'
  | 'condition'
  | 'method'
  | 'sample';

export type CompatibilityVerdict = 'match' | 'convert' | 'unknown';

export interface CompatibilityItem {
  dimension: CompatibilityDimension;
  user_value: string;
  paper_value: string;
  verdict: CompatibilityVerdict;
  reason: string;
}

export interface CompatibilityResult {
  id: string;
  schema_version: string;
  box_id: string;
  dataset_id: string;
  paper_ids: string[];
  comparability_status: CompatibilityLevel;
  items: CompatibilityItem[];
  summary: string;
  created_at: string;
}

export type AnalysisType =
  | 'data_summary'
  | 'comparability_check'
  | 'curve_fit'
  | 'separate_analysis'
  | 'paper_comparison';

export interface ChartPoint {
  x: number | string;
  y: number | null;
}

export interface ChartSeries {
  key: string;
  label: string;
  points: ChartPoint[];
  /** 柱状/分组图可能直接给类别与数值，而没有逐点坐标。 */
  categories?: string[];
  values?: number[];
}

export interface ChartSpec {
  kind: 'scatter' | 'line' | 'bar';
  title: string;
  x_label: string;
  y_label: string;
  x_unit: string | null;
  y_unit: string | null;
  series: ChartSeries[];
  note: string | null;
  /** 后端给出的可绘制点数；箱线图等非散点图没有逐点坐标时仍可用于展示。 */
  point_count?: number | null;
}

export interface AnalysisMetric {
  name: string;
  label: string | null;
  value: number | string | null;
  unit: string | null;
  /** P13 扩展：可比性维度分组；普通指标不带这些字段。 */
  key?: string;
  dimension?: CompatibilityDimension;
  user_value?: string | null;
  paper_value?: string | null;
  verdict?: CompatibilityVerdict;
  reason?: string | null;
  evidence_ids?: string[];
}

/** adapter 归一化后的可比性维度项；组件只消费这个结构。 */
export interface ComparabilityMetric {
  key: string;
  dimension: CompatibilityDimension;
  user_value: string | null;
  paper_value: string | null;
  verdict: CompatibilityVerdict;
  reason: string | null;
  evidence_ids: string[];
}

/** 后端 task 5.4 的逐项核对记录（`AnalysisResult.comparability_checks[]`）。 */
export interface RawComparabilityCheck {
  check_id?: string;
  dimension: string;
  dimension_label?: string;
  item?: string;
  item_label?: string;
  status: string;
  status_label?: string;
  blocking?: boolean;
  left?: Record<string, unknown> | null;
  right?: Record<string, unknown> | null;
  difference?: string;
  impact?: string;
  action?: string;
  evidence_ids?: string[];
}

export interface AnalysisResult {
  id: string;
  schema_version: string;
  box_id: string;
  title: string;
  analysis_type: AnalysisType;
  dataset_ids: string[];
  paper_ids: string[];
  experiment_info_ids: string[];
  variable_mappings: VariableMapping[];
  comparability_status: CompatibilityLevel | null;
  method: string | null;
  summary: string | null;
  metrics: AnalysisMetric[];
  charts: ChartSpec[];
  limitations: string[];
  evidence_ids: string[];
  processing_status: ProcessingStatus;
  /** 可比性检查的逐项结果（5.4）。 */
  comparability_checks?: RawComparabilityCheck[];
  fit_state?: string | null;
  fit_preflight?: Record<string, unknown> | null;
  fit_confirmation?: Record<string, unknown> | null;
  fit_fingerprint?: string | null;
  analysis_groups?: Array<Record<string, unknown>>;
  separation_reasons?: Array<Record<string, unknown>>;
  required_information?: Array<Record<string, unknown>>;
  /** 扩展：partial 的缺失范围说明。 */
  warnings?: string[];
  /** 扩展：failed 时非空，供分析页错误态展示。 */
  error?: ErrorInfo | null;
  created_at: string;
}

export type QaAnswerType =
  | 'box_qa'
  | 'translation'
  | 'paper_summary'
  | 'experiment_extraction'
  | 'paper_comparison'
  | 'data_question';

export interface Citation {
  evidence_id: string;
  paper_id: string | null;
  quote: string;
  page_start: number | null;
  relevance: number | null;
  /** 后端扩展：来源类型（paper_span / note / experiment_card 等）。 */
  source_ref?: {
    source_type: string;
    source_id: string;
    box_id: string;
    label: string | null;
    locator: string | null;
    url: string | null;
  } | null;
}

export interface QARecord {
  id: string;
  schema_version: string;
  box_id: string;
  question: string;
  answer: string | null;
  answer_type: QaAnswerType;
  citations: Citation[];
  processing_status: ProcessingStatus;
  /** 后端扩展：生成该回答的客户端（dev_extractive / deepseek-flash 等）。 */
  client_kind?: string | null;
  /** 仅 processing_status === 'failed' 时非空。 */
  error: ErrorInfo | null;
  /** partial 的缺失范围说明；B 确认字段前前端做前向兼容。 */
  warnings?: string[];
  created_at: string;
  completed_at: string | null;
}

/** 兼容旧命名。 */
export type QaMessage = QARecord;
export type QaTaskType = QaAnswerType;

export interface UploadTicket {
  upload_url: string;
  file_id: string;
  expires_at: string;
  max_bytes: number;
  allowed_mime: string[];
}

export interface SessionInfo {
  authenticated: boolean;
  user_id: string | null;
  display_name: string | null;
}

export interface Note {
  id: string;
  schema_version: string;
  box_id: string;
  title: string | null;
  content: string;
  source: string;
  created_at: string;
  updated_at: string;
}

export interface StandardVariableOption {
  name: string;
  label: string;
  unit: string | null;
  aliases?: string[];
}
