import { isPublicDemo } from '@/config/env';

export function usePublicDemo(): boolean {
  return isPublicDemo;
}
