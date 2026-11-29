import { describe, expect, it } from 'vitest';
import { DEBUG_LINKS } from './debug-page';

describe('debug page links', () => {
  it('所有跳转都指向真实资源路由', () => {
    for (const link of DEBUG_LINKS) {
      expect(link.to).toMatch(
        /^\/box\/box-perovskite\/(paper|data|analysis)\/[^/]+$/,
      );
    }
  });
});
