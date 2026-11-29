import type { LabboxServices } from '@/services/types';
import { httpAnalysisService } from './analyses';
import { httpAuthService } from './auth';
import { httpBoxService } from './boxes';
import { httpDatasetService } from './datasets';
import { httpNotesService } from './notes';
import { httpPaperService } from './papers';
import { httpQaService } from './qa';
import { httpUploadService } from './uploads';
import { httpWhiteboardService } from './whiteboards';

export const httpServices: LabboxServices = {
  auth: httpAuthService,
  boxes: httpBoxService,
  papers: httpPaperService,
  qa: httpQaService,
  datasets: httpDatasetService,
  analyses: httpAnalysisService,
  uploads: httpUploadService,
  notes: httpNotesService,
  whiteboards: httpWhiteboardService,
};

export { API_TIMEOUTS, apiFetch } from '@/lib/api';
export type { ApiRequestOptions, HttpMethod } from '@/lib/api';
