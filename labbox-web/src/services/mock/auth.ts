import type { AuthService } from '@/services/types';
import { mockCall } from './request';

export const mockAuthService: AuthService = {
  getSession: () =>
    mockCall(() => ({
      authenticated: false,
      user_id: null,
      display_name: null,
    })),
  logout: () => mockCall(() => null),
};
