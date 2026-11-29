import type {
  AnalysisResult,
  Box,
  Citation,
  CompatibilityResult,
  Dataset,
  EvidenceSpan,
  ExperimentInfo,
  Paper,
  QARecord,
  TranslationSegment,
  VariableMapping,
} from '@/contracts/domain';
import {
  seedAnalyses,
  seedBoxes,
  seedCompatibility,
  seedDatasets,
  seedEvidence,
  seedExperimentInfos,
  seedMessages,
  seedPapers,
  seedTranslations,
  seedVariableMappings,
} from './seed';

function clone<T>(value: T): T {
  return structuredClone(value);
}

export const db: {
  boxes: Box[];
  papers: Paper[];
  translations: TranslationSegment[];
  evidence: EvidenceSpan[];
  experiments: ExperimentInfo[];
  datasets: Dataset[];
  mappings: VariableMapping[];
  compatibility: CompatibilityResult[];
  analyses: AnalysisResult[];
  messages: QARecord[];
} = {
  boxes: clone(seedBoxes),
  papers: clone(seedPapers),
  translations: clone(seedTranslations),
  evidence: clone(seedEvidence),
  experiments: clone(seedExperimentInfos),
  datasets: clone(seedDatasets),
  mappings: clone(seedVariableMappings),
  compatibility: clone(seedCompatibility),
  analyses: clone(seedAnalyses),
  messages: clone(seedMessages),
};

/* ---------- 解析状态推进 ---------- */

interface PaperRuntime {
  readyAt: number;
  patch: Partial<Paper>;
}

const paperRuntime = new Map<string, PaperRuntime>();

export function schedulePaper(paper_id: string, patch: Partial<Paper>, delayMs: number): void {
  paperRuntime.set(paper_id, { readyAt: Date.now() + delayMs, patch });
}

export function settlePaper(paper: Paper): Paper {
  const runtime = paperRuntime.get(paper.id);
  if (runtime && Date.now() >= runtime.readyAt) {
    Object.assign(paper, runtime.patch);
    paperRuntime.delete(paper.id);
  }
  return paper;
}

export function settlePapers(): void {
  db.papers.forEach(settlePaper);
}

interface DatasetRuntime {
  readyAt: number;
  patch: Partial<Dataset>;
}

const datasetRuntime = new Map<string, DatasetRuntime>();

export function scheduleDataset(dataset_id: string, patch: Partial<Dataset>, delayMs: number): void {
  datasetRuntime.set(dataset_id, { readyAt: Date.now() + delayMs, patch });
}

export function settleDataset(dataset: Dataset): Dataset {
  const runtime = datasetRuntime.get(dataset.id);
  if (runtime && Date.now() >= runtime.readyAt) {
    Object.assign(dataset, runtime.patch);
    datasetRuntime.delete(dataset.id);
  }
  return dataset;
}

/* ---------- 问答状态推进 ---------- */

interface QaRuntime {
  analyzingAt: number;
  doneAt: number;
  finalAnswer: string;
  citations: Citation[];
  warnings: string[];
  error: QARecord['error'];
  partial: boolean;
}

const qaRuntime = new Map<string, QaRuntime>();

export function scheduleAssistant(
  recordId: string,
  data: Omit<QaRuntime, 'analyzingAt' | 'doneAt'> & {
    analyzingInMs?: number;
    doneInMs?: number;
  },
): void {
  const now = Date.now();
  qaRuntime.set(recordId, {
    analyzingAt: now + (data.analyzingInMs ?? 700),
    doneAt: now + (data.doneInMs ?? 1_900),
    finalAnswer: data.finalAnswer,
    citations: data.citations,
    warnings: data.warnings ?? [],
    error: data.error,
    partial: data.partial ?? (data.warnings?.length ?? 0) > 0,
  });
}

export function settleMessage(message: QARecord): QARecord {
  if (message.processing_status !== 'processing') return message;
  const runtime = qaRuntime.get(message.id);
  if (!runtime) return message;

  const now = Date.now();
  if (now >= runtime.doneAt) {
    message.processing_status = runtime.partial ? 'partial' : 'completed';
    message.answer = runtime.finalAnswer;
    message.citations = clone(runtime.citations);
    message.warnings = clone(runtime.warnings);
    // 不变量：完成/部分完成时 error 必须为 null；failed 记录不会走这条完成分支。
    message.error = null;
    message.completed_at = new Date().toISOString();
    qaRuntime.delete(message.id);
  } else if (now >= runtime.analyzingAt) {
    message.answer = '正在整理检索到的证据并生成结论…';
  }
  return message;
}

export function settleMessages(): void {
  db.messages.forEach(settleMessage);
}

/* ---------- 重置 ---------- */

export function resetMockDb(): void {
  db.boxes = clone(seedBoxes);
  db.papers = clone(seedPapers);
  db.translations = clone(seedTranslations);
  db.evidence = clone(seedEvidence);
  db.experiments = clone(seedExperimentInfos);
  db.datasets = clone(seedDatasets);
  db.mappings = clone(seedVariableMappings);
  db.compatibility = clone(seedCompatibility);
  db.analyses = clone(seedAnalyses);
  db.messages = clone(seedMessages);
  paperRuntime.clear();
  datasetRuntime.clear();
  qaRuntime.clear();
}
