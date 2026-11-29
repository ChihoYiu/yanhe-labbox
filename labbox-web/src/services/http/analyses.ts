import { apiFetch } from '@/lib/api';
import type { AnalysisResult } from '@/contracts/domain';
import type { AnalysisService } from '@/services/types';

export const httpAnalysisService: AnalysisService = {
  listAnalyses: (box_id, options) =>
    apiFetch<AnalysisResult[]>(`/boxes/${encodeURIComponent(box_id)}/analyses`, {
      signal: options?.signal,
    }),
  getAnalysis: (analysis_id, options) =>
    apiFetch<AnalysisResult>(`/analyses/${encodeURIComponent(analysis_id)}`, {
      signal: options?.signal,
    }),
  get: (analysis_id, options) =>
    apiFetch<AnalysisResult>(`/analyses/${encodeURIComponent(analysis_id)}`, {
      signal: options?.signal,
    }),
  create: ({ box_id, ...input }) =>
    apiFetch<AnalysisResult>(`/boxes/${encodeURIComponent(box_id)}/analyses`, {
      method: 'POST',
      body: input,
    }),
  confirmComparability: (analysis_id, input) =>
    apiFetch<AnalysisResult>(
      `/analyses/${encodeURIComponent(analysis_id)}/comparability-confirmation`,
      { method: 'POST', body: input },
    ),
  saveToBox: (analysis_id) =>
    apiFetch<AnalysisResult>(
      `/analyses/${encodeURIComponent(analysis_id)}/save-to-box`,
      { method: 'POST' },
    ),
  generate: ({ box_id, dataset_id, paper_ids, compatibility_id }) =>
    apiFetch<AnalysisResult>(`/boxes/${encodeURIComponent(box_id)}/analyses`, {
      method: 'POST',
      body: { dataset_id, paper_ids, compatibility_id },
    }),
  renameAnalysis: (analysis_id, input) =>
    apiFetch<AnalysisResult>(`/analyses/${encodeURIComponent(analysis_id)}`, {
      method: 'PATCH',
      body: input,
    }),
  removeAnalysis: (analysis_id) =>
    apiFetch<null>(`/analyses/${encodeURIComponent(analysis_id)}`, {
      method: 'DELETE',
    }),
};
