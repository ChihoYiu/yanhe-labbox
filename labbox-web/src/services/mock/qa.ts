import type { Citation, EvidenceSpan, QARecord, QaAnswerType } from '@/contracts/domain';
import type { QaService } from '@/services/types';
import { db, scheduleAssistant, settleMessages } from './state';
import { mockCall, mockFail, nextId } from './request';

interface Answer {
  content: string;
  citations: Citation[];
  warnings: string[];
}

function citation(id: string): Citation {
  const item = db.evidence.find((entry) => entry.id === id);
  if (!item) throw new Error(`Mock 证据缺失：${id}`);
  return {
    evidence_id: item.id,
    paper_id: item.paper_id,
    quote: item.text,
    page_start: item.page_start,
    relevance: 0.9,
  };
}

const OFF_TOPIC = [
  '锂硫',
  '固态电解质',
  '钠离子',
  '硅负极',
  '铅泄漏',
  '回收',
  '成本',
  '供应链',
  '锂矿',
];

const CORPUS_TERMS = [
  't80',
  '寿命',
  '稳定',
  '湿热',
  '湿度',
  '温度',
  '老化',
  '效率',
  'pce',
  '方法',
  '条件',
  'peai',
  '降解',
  '论文',
  '文献',
  '第三篇',
  '扫描',
  '实验',
  '数据',
];

function resolveAnswer(question: string): Answer | null {
  const text = question.toLowerCase();

  if (OFF_TOPIC.some((term) => text.includes(term))) {
    return null;
  }
  if (!CORPUS_TERMS.some((term) => text.includes(term))) {
    return null;
  }

  if (text.includes('第三篇') || text.includes('扫描')) {
    return {
      content:
        '第三篇论文（High-throughput aging of perovskite mini-modules）是扫描件，未检测到文本层，解析失败，因此盒内没有它的数据。可以改用“粘贴正文”重新导入后再提问。',
      citations: [],
      warnings: ['第 3 篇论文解析失败，回答不包含其数据。'],
    };
  }

  if (text.includes('t80') || text.includes('寿命')) {
    return {
      content:
        '文献 1 在 85 °C / 85% RH 下 T80 约 1,200 小时（PEAI 组）；文献 2 在 25 °C / 60% RH 下 T80 约 450 小时。两者老化条件不同，不能直接比较数值大小。第三篇为扫描件，正文解析失败，暂无数据。',
      citations: [citation('ev-1'), citation('ev-2')],
      warnings: ['第 3 篇论文解析失败，回答不包含其数据。'],
    };
  }

  if (text.includes('条件') || text.includes('湿度') || text.includes('温度') || text.includes('老化')) {
    return {
      content:
        '文献 1 采用 ISOS-D-3 湿热老化：85 °C、85% RH；文献 2 采用暗态恒湿老化：25 °C、60% RH，每 24 小时测一次。文献 2 的条件与本实验室可直接比较的 CSV 一致。',
      citations: [citation('ev-1'), citation('ev-2'), citation('ev-4')],
      warnings: [],
    };
  }

  if (text.includes('方法') || text.includes('测试') || text.includes('isos')) {
    return {
      content:
        '文献 1 使用 ISOS-D-3 协议，在 85 °C / 85% RH 下记录效率衰减到 80% 的时间；文献 2 在恒湿箱中暗态老化，每 24 小时测量归一化 PCE。两者都以 T80 作为寿命指标。',
      citations: [citation('ev-1'), citation('ev-2'), citation('ev-4')],
      warnings: [],
    };
  }

  if (text.includes('效率') || text.includes('pce')) {
    return {
      content:
        '文献 1 的初始 PCE 为 22.4%（反扫），文献 2 的 12 个器件平均为 19.1%。两者效率接近，但老化条件不同，不能据此判断谁更稳定。',
      citations: [citation('ev-1'), citation('ev-2')],
      warnings: [],
    };
  }

  if (text.includes('添加剂') || text.includes('peai') || text.includes('缺陷')) {
    return {
      content:
        '文献 1 指出 PEAI 添加剂抑制了 PbI2 生成，把缺陷密度降到约三分之一，使 T80 从对照组的 420 小时提升到 1,200 小时。',
      citations: [citation('ev-1'), citation('ev-3')],
      warnings: [],
    };
  }

  if (text.includes('比较') || text.includes('对比') || text.includes('总结')) {
    return {
      content:
        '两篇可解析论文都报告了 T80，但条件差异明显：文献 1 是 85 °C / 85% RH，文献 2 是 25 °C / 60% RH。只有文献 2 与本实验室的 60% RH / 25 °C 数据可比，文献 1 需要条件换算或分开分析。',
      citations: [citation('ev-1'), citation('ev-2')],
      warnings: ['第 3 篇论文解析失败，未纳入比较。'],
    };
  }

  return {
    content:
      '盒内两篇可解析论文分别研究了 PEAI 添加剂（85 °C / 85% RH，T80 1,200 h）和恒湿老化（25 °C / 60% RH，T80 450 h）。第三篇扫描件解析失败，暂无内容。',
    citations: [citation('ev-1'), citation('ev-2'), citation('ev-3')],
    warnings: ['第 3 篇论文解析失败，摘要未覆盖其数据。'],
  };
}

function inferAnswerType(question: string): QaAnswerType {
  if (/(比较|对比|差异)/.test(question)) return 'paper_comparison';
  if (/(总结|概述|结论)/.test(question)) return 'paper_summary';
  if (/(多少|分别|数值|寿命|效率)/.test(question)) return 'experiment_extraction';
  return 'box_qa';
}

export const mockQaService: QaService = {
  listMessages: (box_id, options) =>
    mockCall(() => {
      settleMessages();
      return db.messages.filter((message) => message.box_id === box_id);
    }, options),

  ask: (box_id, { question, answer_type }) =>
    mockCall(() => {
      settleMessages();
      const box = db.boxes.find((item) => item.id === box_id);
      if (!box) return mockFail('NOT_FOUND', '未找到该课题盒子。');

      const trimmed = question.trim();
      if (!trimmed) return mockFail('INTERNAL', '问题不能为空。');

      const answer = resolveAnswer(trimmed);
      if (!answer) {
        return mockFail(
          'INSUFFICIENT_EVIDENCE',
          '盒内证据不足以回答这个问题。可以换成与 T80、湿热老化条件或实验方法相关的问题，或先补充文献。',
          false,
        );
      }

      const now = new Date().toISOString();
      const record: QARecord = {
        id: nextId('qa'),
        schema_version: '1.0',
        box_id,
        question: trimmed,
        answer: null,
        answer_type: answer_type ?? inferAnswerType(trimmed),
        citations: [],
        processing_status: 'processing',
        error: null,
        warnings: [],
        created_at: now,
        completed_at: null,
      };

      db.messages.push(record);
      scheduleAssistant(record.id, {
        finalAnswer: answer.content,
        citations: answer.citations,
        warnings: answer.warnings,
        error: null,
        partial: answer.warnings.length > 0,
        analyzingInMs: 700,
        doneInMs: 1_900,
      });

      return record;
    }),

  clearMessages: (box_id) =>
    mockCall(() => {
      let removed = 0;
      for (let index = db.messages.length - 1; index >= 0; index -= 1) {
        if (db.messages[index]?.box_id === box_id) {
          db.messages.splice(index, 1);
          removed += 1;
        }
      }
      return { removed };
    }),
};

/** 供阅读器「提问本段」演示引用定位使用。 */
export function findCitationEvidence(citationId: string): EvidenceSpan | undefined {
  return db.evidence.find((item) => item.id === citationId);
}
