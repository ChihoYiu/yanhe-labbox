import { apiFetch } from '@/lib/api';
import type { SessionInfo } from '@/contracts/domain';
import type { AuthService } from '@/services/types';

export const httpAuthService: AuthService = {
  getSession: () => apiFetch<SessionInfo>('/me'),
  logout: () => apiFetch<null>('/auth/logout', { method: 'POST' }),
};
