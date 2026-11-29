import { beforeEach, describe, expect, it } from 'vitest';
import { DEMO_BOX_ID } from '@/services';
import { getMockConfig } from '@/services/mock';
import { db } from '@/services/mock/state';
import { resetDemoData, seedDemoData } from './seed';

describe('demo seed', () => {
  beforeEach(() => {
    resetDemoData();
  });

  it('seedDemoData 幂等，不重复写入演示盒子', () => {
    const papers = db.papers.length;
    seedDemoData();
    seedDemoData();
    expect(db.boxes.filter((box) => box.id === DEMO_BOX_ID)).toHaveLength(1);
    expect(db.papers).toHaveLength(papers);
    expect(getMockConfig()).toMatchObject({
      minDelayMs: 200,
      maxDelayMs: 400,
      failureRate: 0,
    });
  });

  it('resetDemoData 丢弃运行时新增并恢复种子覆盖', () => {
    db.papers.push({ ...db.papers[0], id: 'tmp-paper' });
    expect(db.papers.some((paper) => paper.id === 'tmp-paper')).toBe(true);

    resetDemoData();

    expect(db.papers.some((paper) => paper.id === 'tmp-paper')).toBe(false);
    expect(db.papers.some((paper) => paper.id === 'paper-partial')).toBe(true);
    expect(db.papers.some((paper) => paper.id === 'paper-hts')).toBe(true);
    expect(db.messages).toHaveLength(4);
  });
});
