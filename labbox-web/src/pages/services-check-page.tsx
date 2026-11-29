import { useCallback, useEffect, useRef, useState } from 'react';
import { FlaskConical, Play, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { StatusBadge, type StatusKind } from '@/components/ui/status-badge';
import { env } from '@/config/env';
import {
  configureMock,
  DEMO_BOX_ID,
  getMockConfig,
  resetMockDb,
  services,
} from '@/services';

type CheckStatus = 'pending' | 'running' | 'pass' | 'fail';

interface CheckRow {
  id: string;
  name: string;
  status: CheckStatus;
  detail: string;
}

const CHECK_DEFS: Array<{ id: string; name: string }> = [
  { id: 'env', name: '数据源为 Mock' },
  { id: 'boxes', name: '盒子列表' },
  { id: 'papers', name: '论文列表（3 篇，1 篇失败）' },
  { id: 'translations', name: '译文分段' },
  { id: 'parse-failed', name: '失败论文拒绝翻译（PARSE_FAILED）' },
  { id: 'datasets', name: '数据集（可比 / 条件不匹配）' },
  { id: 'compat-ok', name: '可比性检查：comparable' },
  { id: 'compat-bad', name: '可比性检查：not_comparable' },
  { id: 'qa-history', name: '问答历史带 Evidence' },
  { id: 'qa-insufficient', name: '证据不足分支（INSUFFICIENT_EVIDENCE）' },
  { id: 'qa-progress', name: '提问与状态推进（processing→completed）' },
  { id: 'analysis-bad', name: '不可合并时拒绝生成（INCOMPATIBLE_DATA）' },
  { id: 'analysis-ok', name: '可比时生成合并分析' },
  { id: 'upload', name: '上传凭证 + 直传进度' },
  { id: 'upload-type', name: '不支持的文件类型（UNSUPPORTED_TYPE）' },
  { id: 'import-progress', name: '粘贴正文：processing→completed' },
  { id: 'dataset-progress', name: '新数据集：queued→completed' },
  { id: 'link-resolve', name: '链接题录解析（arXiv）' },
  { id: 'paper-file-progress', name: 'PDF 创建论文：processing→completed' },
  { id: 'random-failure', name: '可配置随机失败' },
];

function initialRows(): CheckRow[] {
  return CHECK_DEFS.map((item) => ({ ...item, status: 'pending', detail: '等待运行' }));
}

function brief(value: unknown, max = 140): string {
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  return text.length > max ? `${text.slice(0, max)}…` : text;
}

function statusKind(status: CheckStatus): StatusKind {
  if (status === 'pass') return 'success';
  if (status === 'fail') return 'error';
  if (status === 'running') return 'pending';
  return 'neutral';
}

const wait = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));

export function ServicesCheckPage() {
  const [rows, setRows] = useState<CheckRow[]>(initialRows);
  const [running, setRunning] = useState(false);
  const [current, setCurrent] = useState('');
  const [doneCount, setDoneCount] = useState(0);
  const [uploadPercent, setUploadPercent] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const startedRef = useRef(false);

  const update = useCallback((id: string, patch: Partial<CheckRow>) => {
    setRows((prev) => prev.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  }, []);

  const runAll = useCallback(async () => {
    if (running) return;
    setRunning(true);
    setRows(initialRows());
    setDoneCount(0);
    setElapsed(0);
    setUploadPercent(null);

    const startedAt = Date.now();
    let finished = 0;
    const total = CHECK_DEFS.length;
    let failures = 0;

    resetMockDb();
    configureMock({ failureRate: 0 });

    const step = async (id: string, name: string, task: () => Promise<string>) => {
      setCurrent(name);
      update(id, { status: 'running', detail: '执行中…' });
      try {
        const detail = await task();
        update(id, { status: 'pass', detail });
        finished += 1;
        setDoneCount(finished);
      } catch (error) {
        failures += 1;
        finished += 1;
        setDoneCount(finished);
        update(id, {
          status: 'fail',
          detail: error instanceof Error ? error.message : brief(error),
        });
      }
    };

    try {
      await step('env', '数据源为 Mock', async () => {
        if (env.VITE_DATA_SOURCE !== 'mock') {
          throw new Error(`当前 VITE_DATA_SOURCE=${env.VITE_DATA_SOURCE}，自检必须切到 mock。`);
        }
        return `mock · API ${env.VITE_API_BASE_URL}`;
      });

      await step('boxes', '盒子列表', async () => {
        const result = await services.boxes.listBoxes();
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        const demo = result.data.find((box) => box.id === DEMO_BOX_ID);
        if (!demo) throw new Error('没有找到演示盒子 box-perovskite。');
        return `${result.data.length} 个盒子 · ${demo.name}`;
      });

      await step('papers', '论文列表', async () => {
        const result = await services.papers.listPapers(DEMO_BOX_ID);
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        const failed = result.data.filter((paper) => paper.processing_status === 'failed');
        if (result.data.length !== 3 || failed.length !== 1) {
          throw new Error(`期望 3 篇且 1 篇失败，实际 ${result.data.length} 篇 / ${failed.length} 失败。`);
        }
        return `3 篇 · 失败：${failed[0].title}`;
      });

      await step('translations', '译文分段', async () => {
        const result = await services.papers.translatePaper('paper-additive');
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        if (result.data.length < 3) throw new Error('译文分段少于 3 条。');
        return `${result.data.length} 段译文，均为 ${result.data[0].status}`;
      });

      await step('parse-failed', '失败论文拒绝翻译', async () => {
        const result = await services.papers.translatePaper('paper-hts');
        if (result.ok) throw new Error('解析失败的论文不应返回译文。');
        if (result.error.code !== 'PARSE_FAILED') {
          throw new Error(`期望 PARSE_FAILED，实际 ${result.error.code}`);
        }
        return `${result.error.code}：${result.error.message}`;
      });

      let comparableId = 'compat-comparable';
      let incompatibleId = 'compat-incompatible';

      await step('datasets', '数据集列表', async () => {
        const result = await services.datasets.listDatasets(DEMO_BOX_ID);
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        if (result.data.length !== 2) throw new Error(`期望 2 份数据集，实际 ${result.data.length}。`);
        return result.data.map((dataset) => `${dataset.file_name}（${dataset.row_count} 行）`).join('；');
      });

      await step('compat-ok', '可比性检查：comparable', async () => {
        const result = await services.datasets.checkCompatibility({
          box_id: DEMO_BOX_ID,
          dataset_id: 'ds-comparable',
          paper_ids: ['paper-moisture'],
        });
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        if (result.data.comparability_status !== 'comparable') {
          throw new Error(`期望 comparable，实际 ${result.data.comparability_status}`);
        }
        comparableId = result.data.id;
        return `${result.data.id} · ${result.data.summary}`;
      });

      await step('compat-bad', '可比性检查：not_comparable', async () => {
        const result = await services.datasets.checkCompatibility({
          box_id: DEMO_BOX_ID,
          dataset_id: 'ds-mismatch',
          paper_ids: ['paper-additive', 'paper-moisture'],
        });
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        if (result.data.comparability_status !== 'not_comparable') {
          throw new Error(`期望 not_comparable，实际 ${result.data.comparability_status}`);
        }
        incompatibleId = result.data.id;
        return `${result.data.id} · ${result.data.summary}`;
      });

      await step('qa-history', '问答历史带 Evidence', async () => {
        const result = await services.qa.listMessages(DEMO_BOX_ID);
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        const answered = result.data.find(
          (record) => record.citations.length > 0,
        );
        if (!answered) throw new Error('历史里没有带引用的回答。');
        return `${result.data.length} 条问答 · 引用 ${answered.citations.length} 条证据`;
      });

      await step('qa-insufficient', '证据不足分支', async () => {
        const result = await services.qa.ask(DEMO_BOX_ID, {
          question: '锂硫电池在 1C 下的循环寿命是多少？',
        });
        if (result.ok) throw new Error('无关问题不应得到回答。');
        if (result.error.code !== 'INSUFFICIENT_EVIDENCE') {
          throw new Error(`期望 INSUFFICIENT_EVIDENCE，实际 ${result.error.code}`);
        }
        return result.error.message;
      });

      await step('qa-progress', '提问与状态推进', async () => {
        const asked = await services.qa.ask(DEMO_BOX_ID, {
          question: '三篇论文里，T80 寿命分别是多少？',
          answer_type: 'experiment_extraction',
        });
        if (!asked.ok) throw new Error(`${asked.error.code}：${asked.error.message}`);
        const firstStatus = asked.data.processing_status;
        await wait(2_300);
        const history = await services.qa.listMessages(DEMO_BOX_ID);
        if (!history.ok) throw new Error(`${history.error.code}：${history.error.message}`);
        const settled = history.data.find((message) => message.id === asked.data.id);
        if (!settled) throw new Error('轮询后没有找到刚创建的回答。');
        if (!['completed', 'partial'].includes(settled.processing_status) || settled.citations.length < 2) {
          throw new Error(`回答未完成：status=${settled.processing_status}，引用 ${settled.citations.length} 条。`);
        }
        return `初始 ${firstStatus} → ${settled.processing_status} · ${settled.citations.length} 条证据 · ${(settled.answer ?? '').slice(0, 48)}…`;
      });

      await step('analysis-bad', '不可合并时拒绝生成', async () => {
        const result = await services.analyses.generate({
          box_id: DEMO_BOX_ID,
          dataset_id: 'ds-mismatch',
          paper_ids: ['paper-additive', 'paper-moisture'],
          compatibility_id: incompatibleId,
        });
        if (result.ok) throw new Error('不可比数据不应生成合并分析。');
        if (result.error.code !== 'INCOMPATIBLE_DATA') {
          throw new Error(`期望 INCOMPATIBLE_DATA，实际 ${result.error.code}`);
        }
        return result.error.message;
      });

      await step('analysis-ok', '可比时生成合并分析', async () => {
        const result = await services.analyses.generate({
          box_id: DEMO_BOX_ID,
          dataset_id: 'ds-comparable',
          paper_ids: ['paper-moisture'],
          compatibility_id: comparableId,
        });
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        const r2 = result.data.metrics.find((metric) => metric.name === 'r2')?.value;
        return `${result.data.id} · ${result.data.analysis_type} · R²=${r2 ?? '—'}`;
      });

      let uploadedFileId = '';

      await step('upload', '上传凭证 + 直传进度', async () => {
        const file = new File(
          ['sample_id,t80_h,pce_pct\nL-01,380,20.2\nL-02,402,20.7\n'],
          'perovskite_upload_demo.csv',
          { type: 'text/csv' },
        );
        const ticket = await services.uploads.createUploadTicket({
          name: file.name,
          size: file.size,
          mime: file.type,
        });
        if (!ticket.ok) throw new Error(`${ticket.error.code}：${ticket.error.message}`);
        const progress: number[] = [];
        const uploaded = await services.uploads.putToStorage(ticket.data, file, (percent) => {
          progress.push(percent);
          setUploadPercent(percent);
        });
        if (!uploaded.ok) throw new Error(`${uploaded.error.code}：${uploaded.error.message}`);
        if (progress[progress.length - 1] !== 100) throw new Error('进度没有到 100%。');
        uploadedFileId = uploaded.data.file_id;
        return `ticket ${ticket.data.file_id} · 进度 ${progress.length} 次回调 · 100%`;
      });

      await step('upload-type', '不支持的文件类型', async () => {
        const file = new File(['hello'], 'notes.txt', { type: 'text/plain' });
        const result = await services.uploads.createUploadTicket({
          name: file.name,
          size: file.size,
          mime: file.type,
        });
        if (result.ok) throw new Error('txt 文件不应拿到上传凭证。');
        if (result.error.code !== 'UNSUPPORTED_TYPE') {
          throw new Error(`期望 UNSUPPORTED_TYPE，实际 ${result.error.code}`);
        }
        return result.error.message;
      });

      await step('import-progress', '粘贴正文：processing→completed', async () => {
        const imported = await services.papers.createFromText(DEMO_BOX_ID, {
          title: '粘贴正文导入测试',
          text: '第一段：我们在 60% RH / 25 °C 下重复了老化实验。\n\n第二段：T80 平均为 455 小时，与文献 2 接近。',
        });
        if (!imported.ok) throw new Error(`${imported.error.code}：${imported.error.message}`);
        if (imported.data.processing_status !== 'processing') {
          throw new Error(`导入后应为 processing，实际 ${imported.data.processing_status}`);
        }
        await wait(2_400);
        const paper = await services.papers.getPaper(imported.data.id);
        if (!paper.ok) throw new Error(`${paper.error.code}：${paper.error.message}`);
        if (paper.data.processing_status !== 'completed' || paper.data.pages.length === 0) {
          throw new Error(`解析未完成：status=${paper.data.processing_status}`);
        }
        return `${imported.data.processing_status} → ${paper.data.processing_status} · ${paper.data.pages[0].paragraphs.length} 段`;
      });

      await step('dataset-progress', '新数据集：queued→completed', async () => {
        if (!uploadedFileId) throw new Error('上一步没有拿到 file_id。');
        const created = await services.datasets.createDataset(DEMO_BOX_ID, {
          file_id: uploadedFileId,
          file_name: 'perovskite_upload_demo.csv',
        });
        if (!created.ok) throw new Error(`${created.error.code}：${created.error.message}`);
        if (created.data.processing_status !== 'queued') {
          throw new Error(`创建后应为 queued，实际 ${created.data.processing_status}`);
        }
        await wait(1_900);
        const dataset = await services.datasets.getDataset(created.data.id);
        if (!dataset.ok) throw new Error(`${dataset.error.code}：${dataset.error.message}`);
        if (dataset.data.processing_status !== 'completed') {
          throw new Error(`数据集未解析完成：${dataset.data.processing_status}`);
        }
        return `${created.data.processing_status} → ${dataset.data.processing_status}`;
      });

      await step('link-resolve', '链接题录解析', async () => {
        const result = await services.papers.resolveLink({
          url: 'https://arxiv.org/abs/2401.01234',
        });
        if (!result.ok) throw new Error(`${result.error.code}：${result.error.message}`);
        if (!result.data.title || result.data.authors.length === 0) {
          throw new Error('题录信息缺少标题或作者。');
        }
        return `${result.data.title.slice(0, 40)}… · ${result.data.authors.length} 位作者 · ${result.data.year}`;
      });

      await step('paper-file-progress', 'PDF 创建论文', async () => {
        if (!uploadedFileId) throw new Error('上传步骤没有拿到 file_id。');
        const created = await services.papers.createFromFile(DEMO_BOX_ID, {
          file_id: uploadedFileId,
          file_name: 'perovskite_upload_demo.pdf',
        });
        if (!created.ok) throw new Error(`${created.error.code}：${created.error.message}`);
        if (created.data.processing_status !== 'processing') {
          throw new Error(`创建后应为 processing，实际 ${created.data.processing_status}`);
        }
        await wait(2_800);
        const paper = await services.papers.getPaper(created.data.id);
        if (!paper.ok) throw new Error(`${paper.error.code}：${paper.error.message}`);
        if (paper.data.processing_status !== 'completed' || paper.data.pages.length === 0) {
          throw new Error(`解析未完成：status=${paper.data.processing_status}`);
        }
        return `${created.data.processing_status} → ${paper.data.processing_status} · ${paper.data.pages[0].paragraphs.length} 段`;
      });

      await step('random-failure', '可配置随机失败', async () => {
        configureMock({ failureRate: 1 });
        const result = await services.boxes.getBox(DEMO_BOX_ID);
        configureMock({ failureRate: 0 });
        if (result.ok) throw new Error('failureRate=1 时请求不应成功。');
        if (!result.error.retryable) throw new Error('随机失败应标记为可重试。');
        return `${result.error.code}：${result.error.message}`;
      });
    } finally {
      configureMock({ failureRate: 0 });
      setRunning(false);
      setCurrent('');
      setElapsed(Date.now() - startedAt);
      setDoneCount(total);
      if (failures > 0) {
        setCurrent(`${failures} 项失败，请查看红色条目。`);
      }
    }
  }, [running, update]);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    void runAll();
    // 只在挂载时自动跑一次；重跑由按钮触发。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const config = getMockConfig();
  const passed = rows.filter((row) => row.status === 'pass').length;
  const failed = rows.filter((row) => row.status === 'fail').length;

  return (
    <div className="mx-auto max-w-4xl">
      <p className="text-xs font-medium uppercase tracking-[0.18em] text-ink-muted">
        HIDDEN ROUTE · /SERVICES-CHECK
      </p>
      <h1 className="mt-3 text-3xl leading-tight tracking-tight sm:text-4xl">Mock 服务自检</h1>
      <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-secondary">
        逐项调用 <code className="text-ink">src/services</code>{' '}
        的七个服务，覆盖可比 / 不可比、证据充足 / 不足、解析推进与上传进度。参数来自{' '}
        <code className="text-ink">VITE_*</code> 环境变量。
      </p>

      <section className="mt-6 rounded-lg border border-border bg-surface">
        <header className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-3">
          <FlaskConical className="h-4 w-4 text-ink-muted" aria-hidden />
          <h2 className="text-sm font-medium text-ink">运行环境</h2>
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <StatusBadge status={env.VITE_DATA_SOURCE === 'mock' ? 'success' : 'warn'}>
              {env.VITE_DATA_SOURCE}
            </StatusBadge>
            <StatusBadge status="neutral">
              延迟 {config.minDelayMs}–{config.maxDelayMs} ms
            </StatusBadge>
            <StatusBadge status={config.failureRate > 0 ? 'warn' : 'neutral'}>
              失败率 {config.failureRate.toFixed(2)}
            </StatusBadge>
          </div>
        </header>
        <div className="flex flex-wrap items-center gap-3 px-4 py-3">
          <Button onClick={() => void runAll()} loading={running} variant="primary" size="sm">
            <Play className="h-3.5 w-3.5" aria-hidden />
            重新运行
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={running}
            onClick={() => {
              resetMockDb();
              configureMock({ failureRate: 0 });
              setRows(initialRows());
              setDoneCount(0);
              setCurrent('数据已重置，点“重新运行”验证。');
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden />
            重置演示数据
          </Button>
          <span className="text-xs text-ink-muted nums">
            {doneCount}/{CHECK_DEFS.length} · 通过 {passed} · 失败 {failed}
            {elapsed > 0 ? ` · ${(elapsed / 1000).toFixed(1)} s` : ''}
          </span>
          {uploadPercent !== null ? (
            <span className="text-xs text-ink-secondary nums">上传进度 {uploadPercent}%</span>
          ) : null}
        </div>
        {current ? (
          <div className="border-t border-border px-4 py-2 text-xs text-ink-secondary">
            {running ? '正在执行：' : ''}
            {current}
          </div>
        ) : null}
      </section>

      <section className="mt-6 overflow-hidden rounded-lg border border-border bg-surface">
        <ul className="divide-y divide-border">
          {rows.map((row) => (
            <li key={row.id} className="flex items-start gap-3 px-4 py-3">
              <StatusBadge status={statusKind(row.status)} className="mt-0.5 shrink-0">
                {row.status === 'pass'
                  ? '通过'
                  : row.status === 'fail'
                    ? '失败'
                    : row.status === 'running'
                      ? '执行中'
                      : '待运行'}
              </StatusBadge>
              <div className="min-w-0">
                <p className="text-sm text-ink">{row.name}</p>
                <p className="mt-0.5 break-words text-xs leading-relaxed text-ink-muted">
                  {row.detail}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        这个页面只用于服务层验收，不属于产品导航。自检会重置 Mock
        数据并临时修改随机失败率，结束后恢复为 0。
      </p>
    </div>
  );
}
