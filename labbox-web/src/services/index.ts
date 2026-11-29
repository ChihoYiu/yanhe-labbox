import { env } from '@/config/env';
import { httpServices } from './http';
import { mockServices } from './mock';
import type { LabboxServices } from './types';

/**
 * 唯一服务出口。VITE_DATA_SOURCE=mock 时走本地 Mock，=http 时走成员 B 的远端 API。
 * 组件只 import 这里的 services，不直接 fetch，也不判断数据源。
 */
export const services: LabboxServices =
  env.VITE_DATA_SOURCE === 'http' ? httpServices : mockServices;

export type {
  AnalysisService,
  AnswerSource,
  AnswerStreamHandle,
  AnswerStreamHandlers,
  AnswerStreamRequest,
  AuthService,
  BoxService,
  DatasetService,
  LabboxServices,
  PaperService,
  QaService,
  UploadProgressHandler,
  UploadService,
  NotesService,
  WhiteboardBoard,
  WhiteboardService,
} from './types';

export {
  configureMock,
  createMockAnswerSource,
  DEMO_BOX_ID,
  getMockConfig,
  resetMockConfig,
  resetMockDb,
} from './mock';
export type { MockAnswerMode, MockAnswerSourceOptions } from './mock';
