import { apiFetch } from '@/lib/api';
import type {
  CompatibilityResult,
  Dataset,
  StandardVariableOption,
  VariableMapping,
} from '@/contracts/domain';
import type { DatasetService } from '@/services/types';

const datasetPath = (dataset_id: string) =>
  `/datasets/${encodeURIComponent(dataset_id)}`;

export const httpDatasetService: DatasetService = {
  listDatasets: (box_id, options) =>
    apiFetch<Dataset[]>(`/boxes/${encodeURIComponent(box_id)}/datasets`, {
      signal: options?.signal,
    }),
  listStandardVariables: async (box_id, options) => {
    const path = box_id
      ? `/boxes/${encodeURIComponent(box_id)}/standard-variables`
      : '/standard-variables';
    const response = await apiFetch<{
      schema_version: string;
      version: string;
      variables: StandardVariableOption[];
    }>(path, { signal: options?.signal });
    if (!response.ok) return response;
    return { ...response, data: response.data.variables };
  },
  getDataset: (dataset_id, options) =>
    apiFetch<Dataset>(datasetPath(dataset_id), { signal: options?.signal }),
  listVariableMappings: (dataset_id, options) =>
    apiFetch<VariableMapping[]>(`${datasetPath(dataset_id)}/mappings`, {
      signal: options?.signal,
    }),
  updateVariableMapping: (mappingId, input) =>
    apiFetch<VariableMapping>(`/mappings/${encodeURIComponent(mappingId)}`, {
      method: 'PATCH',
      body: input,
    }),
  saveMapping: ({ id, ...input }) =>
    id
      ? apiFetch<VariableMapping>(`/mappings/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          body: input,
        })
      : apiFetch<VariableMapping>(`${datasetPath(input.dataset_id)}/mappings`, {
          method: 'POST',
          body: input,
        }),
  createDataset: (box_id, input) =>
    apiFetch<Dataset>(`/boxes/${encodeURIComponent(box_id)}/datasets`, {
      method: 'POST',
      body: input,
    }),
  checkCompatibility: ({ box_id, dataset_id, paper_ids }) =>
    apiFetch<CompatibilityResult>(`${datasetPath(dataset_id)}/compatibility`, {
      method: 'POST',
      body: { box_id, paper_ids },
    }),
  getCompatibility: (compatibility_id, options) =>
    apiFetch<CompatibilityResult>(
      `/compatibility/${encodeURIComponent(compatibility_id)}`,
      { signal: options?.signal },
    ),
  renameDataset: (dataset_id, input) =>
    apiFetch<Dataset>(datasetPath(dataset_id), { method: 'PATCH', body: input }),
  removeDataset: (dataset_id) =>
    apiFetch<null>(datasetPath(dataset_id), { method: 'DELETE' }),
};
