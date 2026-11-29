import type { LabboxServices } from '@/services/types';
import { mockAnalysisService } from './analyses';
import { mockAuthService } from './auth';
import { mockBoxService } from './boxes';
import { mockDatasetService } from './datasets';
import { mockNotesService } from './notes';
import { mockPaperService } from './papers';
import { mockQaService } from './qa';
import { mockUploadService } from './uploads';
import { mockWhiteboardService } from './whiteboards';

export const mockServices: LabboxServices = {
  auth: mockAuthService,
  boxes: mockBoxService,
  papers: mockPaperService,
  qa: mockQaService,
  datasets: mockDatasetService,
  analyses: mockAnalysisService,
  uploads: mockUploadService,
  notes: mockNotesService,
  whiteboards: mockWhiteboardService,
};

export { configureMock, getMockConfig, resetMockConfig } from './config';
export { resetMockDb } from './state';
export { DEMO_BOX_ID } from './seed';
export { createMockAnswerSource } from './answer-source';
export type {
  MockAnswerMode,
  MockAnswerSourceOptions,
} from './answer-source';
