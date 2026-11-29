import { useMemo } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { onlineManager } from '@tanstack/react-query';
import {
  ArrowRight,
  Bug,
  Filter,
  FlaskConical,
  MessageSquare,
  RotateCcw,
  ShieldAlert,
  Table2,
  Wifi,
  WifiOff,
  Wrench,
} from 'lucide-react';
import { DEMO_BOX_ID, configureMock } from '@/services';
import { setDebugFlag } from '@/lib/debug/flags';
import { Button } from '@/components/ui/button';
import { EvidenceLink } from '@/components/common/evidence-link';
import { toast } from '@/components/ui/toast';

const BOX = `/box/${DEMO_BOX_ID}`;

interface DebugAction {
  label: string;
  description: string;
  to?: string;
  onRun?: () => void;
  disabledReason?: string;
}

interface DebugGroup {
  id: string;
  title: string;
  icon: typeof Bug;
  actions: DebugAction[];
}

export const DEBUG_LINKS = [
  { label: '论文解析失败', to: `${BOX}/paper/paper-hts` },
  { label: '论文部分解析', to: `${BOX}/paper/paper-partial` },
  { label: '需要确认', to: `${BOX}/analysis/ar-comparability-confirm` },
  { label: '数据不可比', to: `${BOX}/analysis/ar-comparability-incompatible` },
  { label: '合并拟合', to: `${BOX}/analysis/ar-fit` },
  { label: 'CSV 编码错误', to: `${BOX}/data/ds-comparable` },
  { label: 'CSV 文件过大', to: `${BOX}/data/ds-comparable` },
] as const;

export function DebugPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const groups = useMemo<DebugGroup[]>(
    () => [
      {
        id: 'paper',
        title: '论文',
        icon: FlaskConical,
        actions: [
          {
            label: '解析失败',
            description: '打开扫描件论文，查看失败原因与重新解析入口。',
            to: `${BOX}/paper/paper-hts`,
          },
          {
            label: '部分解析',
            description: '打开带 warnings 的论文，查看「正文不完整」提示。',
            to: `${BOX}/paper/paper-partial`,
          },
        ],
      },
      {
        id: 'qa',
        title: '问答',
        icon: MessageSquare,
        actions: [
          ['问答完成', 'qa-2'],
          ['问答部分完成', 'qa-1'],
          ['问答失败', 'qa-3'],
          ['无依据回答', 'qa-4'],
        ].map(([label, id]) => ({
          label,
          description: `种子记录 ${id} 已就绪，等待 P9 问答列表接入。`,
          disabledReason: 'P9 问答 UI 未接入，暂时没有可跳转的真实页面。',
        })),
      },
      {
        id: 'csv',
        title: 'CSV',
        icon: Table2,
        actions: [
          {
            label: '编码不支持',
            description: '打开数据集页并自动弹出上传框，展示 CSV_ENCODING_UNSUPPORTED。',
            to: `${BOX}/data/ds-comparable`,
            onRun: () => {
              setDebugFlag('open-upload', '1');
              setDebugFlag('csv-error', 'CSV_ENCODING_UNSUPPORTED');
            },
          },
          {
            label: '文件过大',
            description: '打开数据集页并自动弹出上传框，展示 CSV_TOO_LARGE。',
            to: `${BOX}/data/ds-comparable`,
            onRun: () => {
              setDebugFlag('open-upload', '1');
              setDebugFlag('csv-error', 'CSV_TOO_LARGE');
            },
          },
        ],
      },
      {
        id: 'comparability',
        title: '可比性',
        icon: Filter,
        actions: [
          {
            label: '需要确认',
            description: '打开 needs_confirmation 分析结果。',
            to: `${BOX}/analysis/ar-comparability-confirm`,
          },
          {
            label: '数据不可比',
            description: '打开 not_comparable 分析结果。',
            to: `${BOX}/analysis/ar-comparability-incompatible`,
          },
        ],
      },
      {
        id: 'fit',
        title: '拟合',
        icon: Wrench,
        actions: [
          {
            label: '合并拟合结果',
            description: '打开已有 curve_fit 结果与限制说明。',
            to: `${BOX}/analysis/ar-fit`,
          },
          {
            label: '拟合失败',
            description: '种子结果与图表 UI 尚未接入。',
            disabledReason: 'P14 拟合确认、图表渲染与保存流程尚未接入。',
          },
        ],
      },
      {
        id: 'network',
        title: '网络与鉴权',
        icon: ShieldAlert,
        actions: [
          {
            label: '断开网络',
            description: '调用 onlineManager，顶部出现等待恢复横幅。',
            onRun: () => {
              onlineManager.setOnline(false);
              toast('warn', '已模拟断网', '恢复网络后请求会自动继续。');
            },
          },
          {
            label: '恢复网络',
            description: '恢复在线状态并显示恢复 toast。',
            onRun: () => onlineManager.setOnline(true),
          },
          {
            label: '401 未授权',
            description: '下一次 Mock 请求强制返回 UNAUTHORIZED。',
            to: BOX,
            onRun: () => {
              queryClient.clear();
              configureMock({ nextError: 'UNAUTHORIZED' });
            },
          },
          {
            label: '模型超时',
            description: '下一次 Mock 请求强制返回 LLM_TIMEOUT。',
            to: `${BOX}/paper/paper-additive`,
            onRun: () => {
              queryClient.clear();
              configureMock({ nextError: 'LLM_TIMEOUT' });
            },
          },
        ],
      },
    ],
    [queryClient],
  );

  function run(action: DebugAction) {
    if (action.disabledReason) return;
    action.onRun?.();
    if (action.to) navigate(action.to);
  }

  return (
    <div className="mx-auto max-w-4xl">
      <p className="flex items-center gap-2 text-xs font-medium uppercase tracking-[0.18em] text-ink-muted">
        <Bug className="h-3.5 w-3.5" aria-hidden />
        调试
      </p>
      <h1 className="mt-2 text-3xl tracking-tight">状态触发器</h1>
      <p className="mt-2 text-sm leading-relaxed text-ink-secondary">
        隐藏路由，用于比赛现场快速跳到各类异常状态。按钮只触发真实存在的 Mock 分支或种子数据；缺少 UI
        的状态会标明原因。
      </p>

      <div className="mt-6 space-y-5">
        {groups.map((group) => {
          const Icon = group.icon;
          return (
            <section
              key={group.id}
              aria-labelledby={`debug-${group.id}`}
              className="rounded-lg border border-border bg-surface p-4"
            >
              <h2
                id={`debug-${group.id}`}
                className="flex items-center gap-2 text-sm font-medium text-ink"
              >
                <Icon className="h-4 w-4 text-ink-muted" aria-hidden />
                {group.title}
              </h2>
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {group.actions.map((action) => (
                  <div
                    key={action.label}
                    className="rounded-md border border-border bg-bg p-3"
                  >
                    <p className="text-xs font-medium text-ink">{action.label}</p>
                    <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                      {action.description}
                    </p>
                    {action.disabledReason ? (
                      <p className="mt-2 text-[11px] leading-relaxed text-warn">
                        {action.disabledReason}
                      </p>
                    ) : null}
                    <Button
                      variant="secondary"
                      size="sm"
                      className="mt-2.5"
                      disabled={Boolean(action.disabledReason)}
                      onClick={() => run(action)}
                    >
                      触发
                      <ArrowRight className="h-3 w-3" aria-hidden />
                    </Button>
                  </div>
                ))}
              </div>
            </section>
          );
        })}
      </div>

      <section className="mt-6 rounded-lg border border-border bg-surface p-4">
        <h2 className="text-sm font-medium text-ink">引用跳转</h2>
        <p className="mt-1 text-xs leading-relaxed text-ink-muted">
          有效引用使用 seed 的 ev-1；404 与无定位入口用于验证缺失态。
        </p>
        <div className="mt-3 flex flex-wrap items-start gap-3">
          <EvidenceLink evidence_id="ev-1" variant="citation" />
          <EvidenceLink evidence_id="ev-1" variant="badge" label="1" />
          <EvidenceLink evidence_id="ev-missing" variant="badge" label="404" fallback_quote="已移除的引用原文" />
          <EvidenceLink
            evidence_id="ev-debug-unlocated"
            variant="badge"
            label="无定位"
            fallback_quote="没有页码与段落序号的调试片段"
          />
        </div>
      </section>

      <div className="mt-6 flex flex-wrap items-center gap-3 text-xs text-ink-muted">
        <Button variant="secondary" size="sm" onClick={() => onlineManager.setOnline(true)}>
          <Wifi className="h-3.5 w-3.5" aria-hidden />
          恢复联网
        </Button>
        <span className="inline-flex items-center gap-1">
          <WifiOff className="h-3 w-3" aria-hidden />
          <RotateCcw className="h-3 w-3" aria-hidden />
          验收路由：
          <Link className="underline underline-offset-2 hover:text-accent" to="/services-check">
            /services-check
          </Link>
          {' · '}
          <Link className="underline underline-offset-2 hover:text-accent" to="/design-system">
            /design-system
          </Link>
        </span>
      </div>
    </div>
  );
}
