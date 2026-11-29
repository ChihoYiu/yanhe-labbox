import type { ApiResponse } from '@/contracts/api';
import type { Edge } from '@xyflow/react';
import type { PaperNode } from '@/lib/whiteboard';
import type {
  AnalysisResult,
  AnalysisType,
  Box,
  CompatibilityResult,
  Dataset,
  ErrorInfo,
  Evidence,
  ExperimentInfo,
  Note,
  Paper,
  QARecord,
  QaAnswerType,
  SessionInfo,
  StandardVariableOption,
  TranslationSegment,
  UploadTicket,
  VariableMapping,
  VariableMappingStatus,
} from '@/contracts/domain';

/**
 * 服务层接口。所有方法返回 ApiResponse<T>：
 * 成功 { ok: true, data, meta }，失败 { ok: false, error, meta }。
 * PATH 与请求/响应字段见注释；HTTP 实现由成员 A 写好，后端行为由成员 B 实现。
 */

/** 读请求可传 AbortSignal；切换盒子/卸载页面时取消未完成请求。 */
export interface ServiceRequestOptions {
  signal?: AbortSignal;
}

export interface AuthService {
  /** GET /me — 当前会话。响应 SessionInfo。由成员 B 实现。 */
  getSession(): Promise<ApiResponse<SessionInfo>>;
  /** POST /auth/logout — 清除会话。响应用 null 表示成功。由成员 B 实现。 */
  logout(): Promise<ApiResponse<null>>;
}

export interface BoxService {
  /** GET /boxes — 课题盒子列表。响应 Box[]。由成员 B 实现。 */
  listBoxes(options?: ServiceRequestOptions): Promise<ApiResponse<Box[]>>;
  /** GET /boxes/{box_id} — 单个盒子。响应 Box。由成员 B 实现。 */
  getBox(box_id: string, options?: ServiceRequestOptions): Promise<ApiResponse<Box>>;
  /** POST /boxes — body {name, description}。响应新建的 Box。由成员 B 实现。 */
  createBox(input: { name: string; description: string }): Promise<ApiResponse<Box>>;
  /** DELETE /boxes/{box_id}?confirm=true — 删除盒子并级联清理盒内资料。 */
  removeBox(box_id: string): Promise<ApiResponse<{ papers: number; datasets: number; analyses: number; notes: number; qa: number }>>;
}

export interface PaperLinkMetadata {
  title: string;
  authors: string[];
  year: number;
  source_url: string;
}

/** 原始 PDF 的访问信息；`url` 为 null 表示该论文没有可渲染的 PDF 原件。 */
export interface PaperPdfSource {
  url: string | null;
  page_count: number | null;
}

export interface PaperService {
  /** GET /boxes/{box_id}/papers — 盒内论文列表。响应 Paper[]。由成员 B 实现。 */
  listPapers(box_id: string, options?: ServiceRequestOptions): Promise<ApiResponse<Paper[]>>;
  /** GET /papers/{paper_id} — 论文详情（含 pages）。响应 Paper。由成员 B 实现。 */
  getPaper(paper_id: string, options?: ServiceRequestOptions): Promise<ApiResponse<Paper>>;
  /** GET /papers/{paper_id}/translations?page={n} — 译文分段。响应 TranslationSegment[]。由成员 B 实现。 */
  listTranslations(
    paper_id: string,
    page_number?: number,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<TranslationSegment[]>>;
  /** POST /papers/{paper_id}/translate — 触发整篇翻译，返回全部分段。响应 TranslationSegment[]。由成员 B 实现。 */
  translatePaper(paper_id: string): Promise<ApiResponse<TranslationSegment[]>>;
  /** POST /papers/{paper_id}/translate-segment — body {page_number, paragraph_index}，翻译单段。响应 TranslationSegment。由成员 B 实现。 */
  translateSegment(
    paper_id: string,
    page_number: number,
    paragraph_index: number,
  ): Promise<ApiResponse<TranslationSegment>>;
  /** GET /papers/{paper_id}/pdf — 原始 PDF 地址与页数；无原件时 url 为 null。响应 PaperPdfSource。由成员 B 实现。 */
  getPdfSource(
    paper_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<PaperPdfSource>>;
  /** GET /papers/{paper_id}/experiment — 结构化实验信息。响应 ExperimentInfo。由成员 B 实现。 */
  getExperimentInfo(
    paper_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<ExperimentInfo>>;
  /** GET /boxes/{box_id}/papers/{paper_id}/experiments — 全部实验记录。 */
  listExperimentInfos(
    box_id: string,
    paper_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<ExperimentInfo[]>>;
  /** POST /boxes/{box_id}/experiments/reextract — 整盒实验信息重抽取。 */
  reextractBoxExperiments(
    box_id: string,
  ): Promise<ApiResponse<{ experiments: number }>>;
  /** GET /boxes/{box_id}/evidence — 盒内可引用证据。响应 Evidence[]。由成员 B 实现。 */
  listEvidence(
    box_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<Evidence[]>>;
  /** GET /evidence/{evidence_id} — 单条证据片段。响应 EvidenceSpan。由成员 B 实现。 */
  getEvidenceSpan(
    evidence_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<Evidence>>;
  /** POST /boxes/{box_id}/papers/file — body {file_id, file_name}，上传完成后建论文。响应 Paper（processing_status=processing）。由成员 B 实现。 */
  createFromFile(
    box_id: string,
    input: { file_id: string; file_name: string },
  ): Promise<ApiResponse<Paper>>;
  /** POST /boxes/{box_id}/papers/text — body {title, text, source_url?}，粘贴正文导入。响应 Paper（processing_status=processing）。由成员 B 实现。 */
  createFromText(
    box_id: string,
    input: { title: string; text: string; source_url?: string },
  ): Promise<ApiResponse<Paper>>;
  /** POST /papers/resolve-link — body {url}，解析链接题录元信息。响应 PaperLinkMetadata。由成员 B 实现。 */
  resolveLink(input: { url: string }): Promise<ApiResponse<PaperLinkMetadata>>;
  /** POST /boxes/{box_id}/papers/link — body {url, title, authors, year}，登记链接建论文。响应 Paper。由成员 B 实现。 */
  createFromLink(
    box_id: string,
    input: { url: string; title: string; authors: string[]; year: number },
  ): Promise<ApiResponse<Paper>>;
  /** POST /papers/{paper_id}/reparse — 重新解析失败的论文。响应 Paper（processing_status 推进）。由成员 B 实现。 */
  reparsePaper(paper_id: string): Promise<ApiResponse<Paper>>;
  /** PATCH /papers/{paper_id} — body {title}，资料树重命名。响应 Paper。由成员 B 实现。 */
  renamePaper(
    paper_id: string,
    input: { title: string },
  ): Promise<ApiResponse<Paper>>;
  /** DELETE /papers/{paper_id} — 从盒子移除论文及其译文、证据与实验信息。响应用 null 表示成功。由成员 B 实现。 */
  removePaper(paper_id: string): Promise<ApiResponse<null>>;
}

export interface QaService {
  /** GET /boxes/{box_id}/qa/messages — 问答历史（按时间升序）。响应 QARecord[]。由成员 B 实现。 */
  listMessages(
    box_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<QARecord[]>>;
  /** POST /boxes/{box_id}/qa — body {question, answer_type?}。响应新产生的 QARecord（processing_status 可为 processing）。由成员 B 实现。 */
  ask(
    box_id: string,
    input: {
      question: string;
      answer_type?: QaAnswerType;
      context?: {
        paper_id?: string;
        paper_title?: string;
        page_number?: number | null;
        paragraph_index?: number | null;
        excerpt?: string | null;
      };
    },
  ): Promise<ApiResponse<QARecord>>;
  /** DELETE /boxes/{box_id}/qa/messages?confirm=true — 清空盒内问答历史。 */
  clearMessages(box_id: string): Promise<ApiResponse<{ removed: number }>>;
}

export type SaveVariableMappingInput = Omit<VariableMapping, 'id' | 'confidence'> & {
  id?: string;
  confidence?: number;
};

export interface DatasetService {
  /** GET /boxes/{box_id}/datasets — 盒内数据集。响应 Dataset[]。由成员 B 实现。 */
  listDatasets(
    box_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<Dataset[]>>;
  /** GET /standard-variables — 后端标准变量候选。 */
  listStandardVariables(
    box_id?: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<StandardVariableOption[]>>;
  /** GET /datasets/{dataset_id} — 数据集详情。响应 Dataset。由成员 B 实现。 */
  getDataset(
    dataset_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<Dataset>>;
  /** GET /datasets/{dataset_id}/mappings — 变量映射。响应 VariableMapping[]。由成员 B 实现。 */
  listVariableMappings(
    dataset_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<VariableMapping[]>>;
  /** PATCH /mappings/{mappingId} — body {status}。响应更新后的 VariableMapping。由成员 B 实现。 */
  updateVariableMapping(
    mappingId: string,
    input: { review_status: VariableMappingStatus },
  ): Promise<ApiResponse<VariableMapping>>;
  /**
   * POST /datasets/{dataset_id}/mappings（新建）或 PATCH /mappings/{id}（更新）。
   * 同一 dataset+column 已存在时按 upsert 处理，返回持久化后的映射。由成员 B 实现。
   */
  saveMapping(input: SaveVariableMappingInput): Promise<ApiResponse<VariableMapping>>;
  /** POST /boxes/{box_id}/datasets — body {file_id, file_name, name?}，上传完成后建数据集（异步解析）。响应 Dataset（processing_status 先 queued）。由成员 B 实现。 */
  createDataset(
    box_id: string,
    input: { file_id: string; file_name: string; name?: string },
  ): Promise<ApiResponse<Dataset>>;
  /** POST /datasets/{dataset_id}/compatibility — body {box_id, paper_ids}。响应 CompatibilityResult。由成员 B 实现。 */
  checkCompatibility(input: {
    box_id: string;
    dataset_id: string;
    paper_ids: string[];
  }): Promise<ApiResponse<CompatibilityResult>>;
  /** GET /compatibility/{compatibility_id} — 回溯可比性结论。响应 CompatibilityResult。由成员 B 实现。 */
  getCompatibility(
    compatibility_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<CompatibilityResult>>;
  /** PATCH /datasets/{dataset_id} — body {file_name}，资料树重命名。响应 Dataset。由成员 B 实现。 */
  renameDataset(
    dataset_id: string,
    input: { file_name: string },
  ): Promise<ApiResponse<Dataset>>;
  /** DELETE /datasets/{dataset_id} — 移除数据集及其映射、依赖分析与可比性结论。响应用 null 表示成功。由成员 B 实现。 */
  removeDataset(dataset_id: string): Promise<ApiResponse<null>>;
}

export interface CreateAnalysisInput {
  box_id: string;
  analysis_type: AnalysisType;
  dataset_id: string;
  paper_ids: string[];
  compatibility_id?: string | null;
  source_analysis_id?: string | null;
}

export interface ConfirmComparabilityInput {
  /** 后端原始维度名（variable_meaning / experimental_conditions …）。 */
  confirmed_dimensions: string[];
}

export interface AnalysisService {
  /** GET /boxes/{box_id}/analyses — 盒内分析结果。响应 AnalysisResult[]。由成员 B 实现。 */
  listAnalyses(
    box_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<AnalysisResult[]>>;
  /** GET /analyses/{analysis_id} — 单个分析结果（图表与溯源）。响应 AnalysisResult。由成员 B 实现。 */
  getAnalysis(
    analysis_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<AnalysisResult>>;
  /** GET /analyses/{analysis_id} — getAnalysis 的语义别名，供 P13/P14 新代码使用。 */
  get(
    analysis_id: string,
    options?: ServiceRequestOptions,
  ): Promise<ApiResponse<AnalysisResult>>;
  /** POST /boxes/{box_id}/analyses — 通用创建（P13 可比性检查、P14 拟合）。响应 AnalysisResult。由成员 B 实现。 */
  create(input: CreateAnalysisInput): Promise<ApiResponse<AnalysisResult>>;
  /** POST /analyses/{analysis_id}/comparability-confirmation — 记录用户已确认的可比性维度。响应 AnalysisResult。由成员 B 实现。 */
  confirmComparability(
    analysis_id: string,
    input: ConfirmComparabilityInput,
  ): Promise<ApiResponse<AnalysisResult>>;
  /** POST /analyses/{analysis_id}/save-to-box — 把分析结果保存到资料树「分析记录」。响应 AnalysisResult。由成员 B 实现。 */
  saveToBox(analysis_id: string): Promise<ApiResponse<AnalysisResult>>;
  /** POST /boxes/{box_id}/analyses — body {dataset_id, paper_ids, compatibility_id}。不可合并时返回 INCOMPATIBLE_DATA。由成员 B 实现。 */
  generate(input: {
    box_id: string;
    dataset_id: string;
    paper_ids: string[];
    compatibility_id: string;
  }): Promise<ApiResponse<AnalysisResult>>;
  /** PATCH /analyses/{analysis_id} — body {method}，资料树重命名分析记录。响应 AnalysisResult。由成员 B 实现。 */
  renameAnalysis(
    analysis_id: string,
    input: { title: string },
  ): Promise<ApiResponse<AnalysisResult>>;
  /** DELETE /analyses/{analysis_id} — 移除分析记录。响应用 null 表示成功。由成员 B 实现。 */
  removeAnalysis(analysis_id: string): Promise<ApiResponse<null>>;
}

export type UploadProgressHandler = (percent: number) => void;

export interface UploadFileMeta {
  name: string;
  size: number;
  mime: string;
}

export interface UploadService {
  /** POST /uploads/tickets — body {file_name, size, mime}。响应 UploadTicket。由成员 B 实现。 */
  createUploadTicket(file: UploadFileMeta): Promise<ApiResponse<UploadTicket>>;
  /**
   * 直传对象存储：PUT {ticket.upload_url}，不经过后端 API。
   * 通过 XMLHttpRequest 上报进度；响应用 {file_id}。由成员 B 实现（提供存储签名与回调）。
   */
  putToStorage(
    ticket: UploadTicket,
    file: File,
    onProgress?: UploadProgressHandler,
  ): Promise<ApiResponse<{ file_id: string }>>;
}

export interface LabboxServices {
  auth: AuthService;
  boxes: BoxService;
  papers: PaperService;
  qa: QaService;
  datasets: DatasetService;
  analyses: AnalysisService;
  uploads: UploadService;
  notes: NotesService;
  whiteboards: WhiteboardService;
}

export interface WhiteboardBoard {
  schema_version: string;
  box_id: string;
  version: number;
  nodes: PaperNode[];
  edges: Edge[];
  updated_at: string | null;
}

export interface WhiteboardService {
  /** GET /boxes/{box_id}/whiteboard — 共享白板快照。 */
  get(box_id: string, options?: ServiceRequestOptions): Promise<ApiResponse<WhiteboardBoard>>;
  /** PUT /boxes/{box_id}/whiteboard — 带 base_version 的乐观并发保存。 */
  save(
    box_id: string,
    input: { nodes: PaperNode[]; edges: Edge[]; base_version: number },
  ): Promise<ApiResponse<WhiteboardBoard>>;
}

export interface NotesService {
  /** GET /boxes/{box_id}/notes — 盒内笔记。 */
  list(box_id: string, options?: ServiceRequestOptions): Promise<ApiResponse<Note[]>>;
  /** POST /boxes/{box_id}/notes — body {title?, content, source?}。 */
  create(
    box_id: string,
    input: { title?: string; content: string; source?: string },
  ): Promise<ApiResponse<Note>>;
  /** PATCH /notes/{note_id} — body {title?, content?}。 */
  update(
    note_id: string,
    input: { title?: string; content?: string },
  ): Promise<ApiResponse<Note>>;
  /** DELETE /notes/{note_id}。 */
  remove(note_id: string): Promise<ApiResponse<null>>;
}

/* ---------- P8/P9 问答流式抽象（HTTP 版等 B 定 SSE 后再实现） ---------- */

export interface AnswerStreamRequest {
  box_id: string;
  question: string;
  answer_type?: QaAnswerType;
}

export interface AnswerStreamHandlers {
  /** 拿到记录身份与初始状态（processing/queued）。 */
  onRecord: (record: QARecord) => void;
  /** 增量 token；只累加到本地 buffer。 */
  onToken: (text: string) => void;
  /** 最终真值；此时必须丢弃 token buffer，以 record 为准。 */
  onDone: (record: QARecord) => void;
  onError: (error: ErrorInfo) => void;
}

export interface AnswerStreamHandle {
  abort: () => void;
}

export interface AnswerSource {
  start: (request: AnswerStreamRequest, handlers: AnswerStreamHandlers) => AnswerStreamHandle;
}
