import { apiFetch, API_TIMEOUTS } from '@/lib/api';
import type { Evidence, ExperimentInfo, Paper, TranslationSegment } from '@/contracts/domain';
import type { PaperService, PaperLinkMetadata, PaperPdfSource } from '@/services/types';

const paperPath = (paper_id: string) => `/papers/${encodeURIComponent(paper_id)}`;

export const httpPaperService: PaperService = {
  listPapers: (box_id, options) =>
    apiFetch<Paper[]>(`/boxes/${encodeURIComponent(box_id)}/papers`, {
      signal: options?.signal,
    }),
  getPaper: (paper_id, options) =>
    apiFetch<Paper>(paperPath(paper_id), { signal: options?.signal }),
  listTranslations: (paper_id, page_number, options) =>
    apiFetch<TranslationSegment[]>(`${paperPath(paper_id)}/translations`, {
      query: { page: page_number },
      signal: options?.signal,
    }),
  translatePaper: (paper_id) =>
    apiFetch<TranslationSegment[]>(`${paperPath(paper_id)}/translate`, {
      method: 'POST',
      timeoutMs: API_TIMEOUTS.long,
    }),
  translateSegment: (paper_id, page_number, paragraph_index) =>
    apiFetch<TranslationSegment>(`${paperPath(paper_id)}/translate-segment`, {
      method: 'POST',
      body: { page_number, paragraph_index },
      timeoutMs: API_TIMEOUTS.qa,
    }),
  getPdfSource: (paper_id, options) =>
    apiFetch<PaperPdfSource>(`${paperPath(paper_id)}/pdf`, {
      signal: options?.signal,
    }),
  getExperimentInfo: (paper_id, options) =>
    apiFetch<ExperimentInfo>(`${paperPath(paper_id)}/experiment`, {
      signal: options?.signal,
    }),
  listExperimentInfos: (box_id, paper_id, options) =>
    apiFetch<ExperimentInfo[]>(
      `/boxes/${encodeURIComponent(box_id)}/papers/${encodeURIComponent(paper_id)}/experiments`,
      { signal: options?.signal },
    ),
  reextractBoxExperiments: (box_id) =>
    apiFetch<{ experiments: number }>(
      `/boxes/${encodeURIComponent(box_id)}/experiments/reextract`,
      { method: 'POST', timeoutMs: API_TIMEOUTS.long },
    ),
  listEvidence: (box_id, options) =>
    apiFetch<Evidence[]>(`/boxes/${encodeURIComponent(box_id)}/evidence`, {
      signal: options?.signal,
    }),
  getEvidenceSpan: (evidence_id, options) =>
    apiFetch<Evidence>(`/evidence/${encodeURIComponent(evidence_id)}`, {
      signal: options?.signal,
    }),
  createFromFile: (box_id, input) =>
    apiFetch<Paper>(`/boxes/${encodeURIComponent(box_id)}/papers/file`, {
      method: 'POST',
      body: input,
      timeoutMs: API_TIMEOUTS.long,
    }),
  createFromText: (box_id, input) =>
    apiFetch<Paper>(`/boxes/${encodeURIComponent(box_id)}/papers/text`, {
      method: 'POST',
      body: input,
    }),
  resolveLink: (input) =>
    apiFetch<PaperLinkMetadata>('/papers/resolve-link', {
      method: 'POST',
      body: input,
    }),
  createFromLink: (box_id, input) =>
    apiFetch<Paper>(`/boxes/${encodeURIComponent(box_id)}/papers/link`, {
      method: 'POST',
      body: input,
    }),
  reparsePaper: (paper_id) =>
    apiFetch<Paper>(`${paperPath(paper_id)}/reparse`, {
      method: 'POST',
      timeoutMs: API_TIMEOUTS.long,
    }),
  renamePaper: (paper_id, input) =>
    apiFetch<Paper>(paperPath(paper_id), { method: 'PATCH', body: input }),
  removePaper: (paper_id) =>
    apiFetch<null>(paperPath(paper_id), { method: 'DELETE' }),
};
