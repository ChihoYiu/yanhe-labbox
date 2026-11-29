import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { LineChart, Upload } from 'lucide-react';
import { services } from '@/services';
import { usePublicDemo } from '@/hooks/use-public-demo';
import { ApiCallError, errorMessage, unwrap } from '@/lib/errors';
import { getApiErrorCopy } from '@/lib/api-error-copy';
import { getErrorMessage } from '@/lib/copy/error-codes';
import { ErrorState } from '@/components/ui/error-state';
import { Skeleton } from '@/components/ui/skeleton';
import { StatusBadge, type StatusKind } from '@/components/ui/status-badge';
import { Button } from '@/components/ui/button';
import { toast } from '@/components/ui/toast';
import { FileDropzone } from '@/components/common/file-dropzone';
import { useWorkspaceContext } from '@/pages/box/workspace-context';
import { consumeDebugFlag } from '@/lib/debug/flags';
import { DatasetUploadDialog } from './dataset-upload-dialog';
import { DatasetMappingPanel } from './dataset-mapping-panel';
import { DetailSkeleton, WorkspacePage } from '@/pages/box/page-shell';

const STATUS_MAP: Record<string, { kind: StatusKind; label: string }> = {
  completed: { kind: 'success', label: '已就绪' },
  partial: { kind: 'warn', label: '部分就绪' },
  queued: { kind: 'pending', label: '等待解析' },
  processing: { kind: 'pending', label: '解析中' },
  failed: { kind: 'error', label: '解析失败' },
};

const TYPE_LABEL: Record<string, string> = {
  number: '数值',
  category: '分类',
  datetime: '日期',
  text: '文本',
  mixed: '混合',
};

const ROLE_LABEL: Record<string, string> = {
  independent: '自变量',
  dependent: '因变量',
  condition: '条件',
  identifier: '标识',
  other: '其他',
  unknown: '未识别',
};

export function DatasetView({ dataset_id }: { dataset_id: string }) {
  const { box_id, papers } = useWorkspaceContext();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [uploadOpen, setUploadOpen] = useState(false);
  const publicDemo = usePublicDemo();
  const [seedFile, setSeedFile] = useState<File | null>(null);
  const [generating, setGenerating] = useState(false);

  useEffect(() => {
    if (!consumeDebugFlag('open-upload')) return;
    setSeedFile(null);
    setUploadOpen(true);
  }, [dataset_id]);
  const query = useQuery({
    queryKey: ['dataset', dataset_id],
    queryFn: ({ signal }) =>
      services.datasets.getDataset(dataset_id, { signal }).then(unwrap),
    enabled: Boolean(dataset_id),
    staleTime: 60_000,
    refetchInterval: (current) => {
      const status = current.state.data?.processing_status;
      return status === 'queued' || status === 'processing' ? 1800 : false;
    },
  });

  if (query.isPending) return <DetailSkeleton />;

  if (query.error) {
    const copy = getApiErrorCopy(query.error);
    return (
      <WorkspacePage>
        <ErrorState
          variant="full"
          title={copy.title}
          reason={copy.reason}
          hint={copy.hint}
          code={query.error instanceof ApiCallError ? query.error.code : undefined}
          details={
            query.error instanceof ApiCallError
              ? `request_id: ${query.error.meta.request_id}`
              : undefined
          }
          onRetry={() => void query.refetch()}
          retryable={
            query.error instanceof ApiCallError ? query.error.retryable : true
          }
          retrying={query.isFetching}
        />
      </WorkspacePage>
    );
  }

  const dataset = query.data;
  const status = STATUS_MAP[dataset.processing_status] ?? STATUS_MAP.queued;
  const previewRows = dataset.preview_rows.slice(0, 5);
  const columns =
    dataset.columns.length > 0
      ? dataset.columns.map((column) => column.name)
      : Object.keys(previewRows[0] ?? {});
  const isParsing =
    dataset.processing_status === 'queued' || dataset.processing_status === 'processing';
  const isEmpty = dataset.processing_status === 'completed' && columns.length === 0;

  async function generateSummary() {
    if (!box_id || generating) return;
    setGenerating(true);
    try {
      const result = await services.analyses
        .create({
          box_id,
          analysis_type: 'data_summary',
          dataset_id: dataset.id,
          paper_ids: (papers ?? []).map((paper) => paper.id),
        })
        .then(unwrap);
      const saved = await services.analyses.saveToBox(result.id).then(unwrap);
      void queryClient.invalidateQueries({ queryKey: ['analyses', box_id] });
      void queryClient.invalidateQueries({ queryKey: ['box', box_id] });
      navigate(`/box/${box_id}/analysis/${saved.id}`);
    } catch (cause) {
      toast('error', '分析未完成', errorMessage(cause));
    } finally {
      setGenerating(false);
    }
  }

  return (
    <WorkspacePage className="max-w-4xl">
      <p className="lab-kicker">数据集 · Dataset</p>
      <h1 className="mt-3 flex min-w-0 flex-wrap items-center gap-3 font-serif text-3xl leading-[1.1] tracking-[-0.03em] [overflow-wrap:anywhere] sm:text-4xl">
        {dataset.file_name}
        <StatusBadge status={status.kind}>{status.label}</StatusBadge>
      </h1>

      <div className="lab-mono mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] uppercase tracking-[0.1em] text-ink-secondary">
        <span>{dataset.row_count ?? '—'} rows</span>
        <span aria-hidden>/</span>
        <span>{dataset.column_count ?? dataset.columns.length} columns</span>
        {dataset.encoding ? (
          <>
            <span aria-hidden>/</span>
            <span>{dataset.encoding}</span>
          </>
        ) : null}
      </div>

      <div className="mt-4 flex justify-end gap-2">
        {dataset.processing_status === 'completed' || dataset.processing_status === 'partial' ? (
          <Button
            variant="secondary"
            size="sm"
            loading={generating}
            disabled={generating}
            onClick={() => void generateSummary()}
          >
            <LineChart className="h-3.5 w-3.5" aria-hidden />
            生成数据摘要
          </Button>
        ) : null}
        {publicDemo ? null : (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              setSeedFile(null);
              setUploadOpen(true);
            }}
          >
            <Upload className="h-3.5 w-3.5" aria-hidden />
            上传新数据集
          </Button>
        )}
      </div>

      {isParsing ? (
        <div role="status" className="mt-8">
          <div className="border border-border bg-surface px-4 py-4">
            <p className="lab-kicker">Parsing</p>
            <p className="mt-2 font-serif text-xl text-ink">正在解析数据</p>
            <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
              完成后会列出字段、缺失数与预览行；期间可以先浏览其他资料。
            </p>
          </div>
          <div className="mt-3 space-y-2">
            {[0, 1, 2].map((index) => (
              <Skeleton key={index} variant="table-row" />
            ))}
          </div>
        </div>
      ) : null}

      {dataset.processing_status === 'failed' ? (
        <ErrorState
          className="mt-6"
          variant="full"
          code={dataset.error?.code}
          reason={
            dataset.error
              ? getErrorMessage(dataset.error.code, dataset.error.message)
              : dataset.warnings[0] ?? '文件已上传，但没能读出字段与预览行。'
          }
          hint="变量映射与分析依赖解析结果；可以移除这个数据集后重新上传一份 CSV。"
          onRetry={() => setUploadOpen(true)}
          retryLabel="重新上传 CSV"
        />
      ) : null}

      {(dataset.processing_status === 'completed' ||
        dataset.processing_status === 'partial') &&
      !isEmpty ? (
        <>
          {dataset.warnings.length > 0 ? (
            <div
              role="status"
              className="mt-5 border-t border-warn bg-surface px-3 py-2 text-xs leading-relaxed text-ink-secondary"
            >
              <span className="lab-mono text-[9px] uppercase tracking-[0.1em] text-warn">数据提示</span>{' '}
              / {dataset.warnings.join('；')}
            </div>
          ) : null}

          <p className="mt-6 max-w-[72ch] border-l border-accent pl-4 text-sm leading-7 text-ink-secondary">
            {dataset.summary_text ??
              (typeof dataset.summary === 'string' ? dataset.summary : '')}
          </p>

          <section className="mt-10">
            <div className="flex items-end justify-between border-b border-border pb-2">
              <div>
                <p className="lab-kicker">Schema</p>
                <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">字段</h2>
              </div>
              <span className="lab-mono text-[10px] text-ink-muted">{dataset.columns.length}</span>
            </div>
            <div className="mt-3 overflow-x-auto border border-border bg-surface">
              <table
                aria-label="字段列表"
                className="w-full min-w-[620px] border-collapse text-left text-sm"
              >
                <thead>
                  <tr className="border-b border-border text-[10px] uppercase tracking-[0.08em] text-ink-muted">
                    <th scope="col" className="px-3 py-2 font-medium">列名</th>
                    <th scope="col" className="px-3 py-2 font-medium">类型</th>
                    <th scope="col" className="px-3 py-2 font-medium">角色</th>
                    <th scope="col" className="px-3 py-2 font-medium">单位</th>
                    <th scope="col" className="px-3 py-2 font-medium">缺失值</th>
                    <th scope="col" className="px-3 py-2 font-medium">核对</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {dataset.columns.map((column) => (
                    <tr key={column.name}>
                      <td className="px-3 py-2 text-ink">
                        {column.display_name || column.name}
                      </td>
                      <td className="px-3 py-2 text-ink-secondary lab-mono text-[11px]">
                        {TYPE_LABEL[column.data_type] ?? column.data_type}
                      </td>
                      <td className="px-3 py-2 text-ink-secondary lab-mono text-[11px]">
                        {ROLE_LABEL[column.role] ?? column.role}
                      </td>
                      <td className="px-3 py-2 text-ink-secondary lab-mono text-[11px]">
                        {column.unit ?? '—'}
                      </td>
                      <td className="px-3 py-2 text-ink-secondary lab-mono text-[11px]">
                        {column.missing_count}
                      </td>
                      <td className="px-3 py-2 text-ink-secondary lab-mono text-[11px]">
                        {column.review_status === 'confirmed' ? '已确认' : '待核对'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="mt-10">
            <div className="flex items-end justify-between border-b border-border pb-2">
              <div>
                <p className="lab-kicker">Preview</p>
                <h2 className="mt-1 font-serif text-2xl tracking-[-0.02em] text-ink">预览</h2>
              </div>
              <span className="lab-mono text-[10px] text-ink-muted">first {previewRows.length} rows</span>
            </div>
            <div className="mt-3 overflow-x-auto border border-border bg-surface">
              <table
                aria-label="数据预览"
                className="w-full min-w-[560px] border-collapse text-left text-xs"
              >
                <thead>
                  <tr className="border-b border-border text-ink-muted">
                    {columns.map((column) => (
                      <th
                        key={column}
                        scope="col"
                        className="whitespace-nowrap px-3 py-2 font-medium"
                      >
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {previewRows.map((row, index) => (
                    <tr key={index}>
                      {columns.map((column) => (
                        <td
                          key={column}
                          className="whitespace-nowrap px-3 py-2 text-ink-secondary lab-mono text-[11px]"
                        >
                          {row[column] ?? '—'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <DatasetMappingPanel dataset={dataset} />
        </>
      ) : null}

      {isEmpty ? (
        <div className="mt-6">
          <FileDropzone
            accept=".csv,text/csv"
            file={seedFile}
            onSelect={(next) => {
              if (next) {
                setSeedFile(next);
                setUploadOpen(true);
              } else {
                setSeedFile(null);
              }
            }}
            title="把 CSV 拖到这里，或点击选择"
            hint="解析成功但没有识别到数据行时，可以上传一份新的 CSV。"
          />
          <p className="mt-2 text-xs leading-relaxed text-ink-muted">
            未识别到数据行，请检查文件内容。
          </p>
        </div>
      ) : null}
      <DatasetUploadDialog
        box_id={box_id}
        open={uploadOpen}
        initialFile={seedFile}
        onOpenChange={(next) => {
          setUploadOpen(next);
          if (!next) setSeedFile(null);
        }}
      />
    </WorkspacePage>
  );
}
