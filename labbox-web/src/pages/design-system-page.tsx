import { useState, type ReactNode } from 'react';
import {
  ArrowRight,
  FileSearch,
  Inbox,
  Plus,
  RotateCcw,
  Trash2,
} from 'lucide-react';
import { AsyncStateDemo } from '@/components/feature/async-state-demo';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { FadeIn } from '@/components/ui/fade-in';
import { NetworkBanner } from '@/components/ui/network-banner';
import { PulseHighlight } from '@/components/ui/pulse-highlight';
import { Skeleton } from '@/components/ui/skeleton';
import { StaggerList } from '@/components/ui/stagger-list';
import { StatusBadge } from '@/components/ui/status-badge';
import { Stepper } from '@/components/ui/stepper';
import { toast } from '@/components/ui/toast';
import { cn } from '@/lib/utils';

interface SectionProps {
  id: string;
  title: string;
  description?: string;
  children: ReactNode;
}

function Section({ id, title, description, children }: SectionProps) {
  return (
    <section id={id} className="mt-12 scroll-mt-24 border-t border-border pt-8">
      <h2 className="text-2xl">{title}</h2>
      {description ? (
        <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-ink-secondary">
          {description}
        </p>
      ) : null}
      <div className="mt-5">{children}</div>
    </section>
  );
}

function Label({ children }: { children: ReactNode }) {
  return (
    <p className="mb-2 text-xs font-medium uppercase tracking-[0.12em] text-ink-muted">
      {children}
    </p>
  );
}

const CORE_TOKENS = [
  { token: 'bg', cssVar: '--bg', role: '页面底色' },
  { token: 'surface', cssVar: '--surface', role: '卡片 / 浮层表面' },
  { token: 'border', cssVar: '--border', role: '1px 分隔线' },
  { token: 'text', cssVar: '--text', role: '主文本' },
  { token: 'text-secondary', cssVar: '--text-secondary', role: '次要文本' },
  { token: 'text-muted', cssVar: '--text-muted', role: '弱化 / 占位' },
  { token: 'accent', cssVar: '--accent', role: '强调色 / 焦点' },
  { token: 'accent-soft', cssVar: '--accent-soft', role: '强调淡底' },
  { token: 'overlay', cssVar: '--overlay', role: '对话框遮罩' },
];

const STATUS_TOKENS = [
  { token: 'success', cssVar: '--success', role: '成功' },
  { token: 'success-soft', cssVar: '--success-soft', role: '成功淡底' },
  { token: 'warn', cssVar: '--warn', role: '警告' },
  { token: 'warn-soft', cssVar: '--warn-soft', role: '警告淡底' },
  { token: 'error', cssVar: '--error', role: '错误' },
  { token: 'error-soft', cssVar: '--error-soft', role: '错误淡底' },
];

const RADII = [
  { name: 'rounded-sm', value: '8px' },
  { name: 'rounded-md', value: '10px' },
  { name: 'rounded-lg', value: '12px' },
];

const SPACING = [4, 8, 12, 16, 24, 32];

const STEPS = [
  { title: '导入论文', description: 'PDF 或粘贴正文，解析完成后进入资料树。', status: 'done' as const },
  { title: '确认变量映射', description: '只有当列名与单位被确认后，才允许进入分析。', status: 'current' as const },
  { title: '生成分析', description: '可比性检查通过后，才合并拟合。', status: 'upcoming' as const },
];

function ErrorDemo() {
  const [retrying, setRetrying] = useState(false);

  function handleRetry() {
    setRetrying(true);
    window.setTimeout(() => {
      setRetrying(false);
      toast('info', '已触发重试', '这是设计系统的演示状态，不会发出真实请求。');
    }, 900);
  }

  return (
    <ErrorState
      reason="远端返回 502：解析服务暂时不可用。"
      hint="下一步：等待片刻后重试；若持续失败，请把详情发给成员 B。"
      details={'GET /papers/parse → 502 Bad Gateway\n这是演示内容，没有发出真实请求。'}
      onRetry={handleRetry}
      retrying={retrying}
    />
  );
}

export function DesignSystemPage() {
  const [pulseKey, setPulseKey] = useState(0);
  const [fadeKey, setFadeKey] = useState(0);
  const [staggerKey, setStaggerKey] = useState(0);
  const [confirmOpen, setConfirmOpen] = useState(false);

  return (
    <div className="mx-auto max-w-6xl">
      <FadeIn>
        <p className="text-xs font-medium uppercase tracking-[0.18em] text-ink-muted">
          Hidden route · /design-system
        </p>
        <h1 className="mt-3 text-4xl tracking-tight sm:text-5xl">设计系统</h1>
        <p className="mt-3 max-w-2xl text-sm leading-relaxed text-ink-secondary">
          验收用隐藏页面：token、字体、阴影、圆角、间距、动效与全部通用组件的基本态。切换右上角主题可查看深色值。
          hover / focus-visible / disabled / loading 四态与 loading / empty / error 三态均在此可见。
        </p>
      </FadeIn>

      <nav className="mt-6 flex flex-wrap gap-x-4 gap-y-2 border-y border-border py-3 text-xs">
        {[
          ['tokens', 'Token'],
          ['typography', '字体与层级'],
          ['buttons', '按钮四态'],
          ['status', '状态与步骤'],
          ['motion', '动效'],
          ['async', '异步三态'],
          ['feedback', '空 / 错 / 通知'],
        ].map(([id, label]) => (
          <a
            key={id}
            href={`#${id}`}
            className="rounded-sm text-ink-secondary transition-colors duration-fast ease-standard hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring"
          >
            {label}
          </a>
        ))}
      </nav>

      <Section
        id="tokens"
        title="颜色 Token"
        description="状态永远由图标 + 文字 + 细线表达；淡底只用于小面积徽标。禁止大面积纯色块。"
      >
        <Label>核心</Label>
        <div className="overflow-x-auto rounded-lg border border-border">
          <table className="w-full min-w-[640px] text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-ink-muted">
                <th className="px-4 py-2.5 font-medium">Token</th>
                <th className="px-4 py-2.5 font-medium">用途</th>
                <th className="px-4 py-2.5 font-medium">当前</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {CORE_TOKENS.map((item) => (
                <tr key={item.token}>
                  <td className="whitespace-nowrap px-4 py-2.5 font-mono text-xs text-ink">
                    {item.token}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-ink-secondary">{item.role}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className="inline-block h-5 w-9 rounded-sm border border-border"
                      style={{ background: `var(${item.cssVar})` }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="mt-6">
          <Label>状态色（低饱和三档）</Label>
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-ink-muted">
                  <th className="px-4 py-2.5 font-medium">Token</th>
                  <th className="px-4 py-2.5 font-medium">用途</th>
                  <th className="px-4 py-2.5 font-medium">当前</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {STATUS_TOKENS.map((item) => (
                  <tr key={item.token}>
                    <td className="whitespace-nowrap px-4 py-2.5 font-mono text-xs text-ink">
                      {item.token}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-ink-secondary">{item.role}</td>
                    <td className="px-4 py-2.5">
                      <span
                        className="inline-block h-5 w-9 rounded-sm border border-border"
                        style={{ background: `var(${item.cssVar})` }}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </Section>

      <Section
        id="typography"
        title="字体、层级与基础尺度"
        description="界面统一使用 DengXian / 等线，数字使用 tabular-nums。阴影只有两级，圆角 8 / 10 / 12，间距 4pt 网格。"
      >
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-lg border border-border p-5">
            <Label>标题 · 等线</Label>
            <p className="font-serif text-3xl leading-tight">把论文放进同一个盒子</p>
            <p className="mt-3 text-xs text-ink-muted">正文 · 等线</p>
            <p className="mt-1 text-sm leading-relaxed text-ink-secondary">
              盒内资料、变量映射与可比性判断都以细线、留白和排版层级分层，不用大面积色块。
            </p>
            <p className="mt-3 text-sm text-ink-muted">弱化文本</p>
            <p className="mt-3 text-sm text-ink nums">吸附容量 86.40 mg/g · R² 0.987 · 1,234.56</p>
          </div>

          <div className="space-y-5">
            <div className="rounded-lg border border-border p-5">
              <Label>圆角</Label>
              <div className="flex flex-wrap gap-3">
                {RADII.map((item) => (
                  <div key={item.name} className="text-center">
                    <div className={cn('h-12 w-20 border border-border bg-bg', item.name)} />
                    <p className="mt-1.5 text-xs text-ink-muted">
                      {item.value}
                    </p>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-lg border border-border p-5">
              <Label>阴影</Label>
              <div className="flex flex-wrap gap-4">
                <div className="flex h-12 w-24 items-center justify-center rounded-sm border border-border bg-surface shadow-sm text-xs text-ink-muted">
                  shadow-sm
                </div>
                <div className="flex h-12 w-24 items-center justify-center rounded-sm border border-border bg-surface shadow-md text-xs text-ink-muted">
                  shadow-md
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="mt-5 rounded-lg border border-border p-5">
          <Label>间距 · 4pt 网格</Label>
          <div className="space-y-2">
            {SPACING.map((value) => (
              <div key={value} className="flex items-center gap-3">
                <span className="w-10 text-right text-xs text-ink-muted nums">{value}</span>
                <span
                  className="h-2 rounded-sm border border-accent-border bg-accent-soft"
                  style={{ width: value * 3 }}
                />
              </div>
            ))}
          </div>
        </div>
      </Section>

      <Section
        id="buttons"
        title="按钮四态"
        description="每个交互元素都具备 hover / focus-visible / disabled / loading。下排为静态示意，方便验收截图。"
      >
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {[
            { label: '默认', node: <Button>保存分析</Button> },
            {
              label: '悬停',
              node: <Button className="bg-accent-hover">保存分析</Button>,
            },
            {
              label: '聚焦',
              node: (
                <Button className="ring-2 ring-accent-ring ring-offset-2 ring-offset-bg">
                  保存分析
                </Button>
              ),
            },
            { label: '禁用', node: <Button disabled>保存分析</Button> },
            { label: '加载中', node: <Button loading>保存分析</Button> },
          ].map((state) => (
            <div key={state.label} className="rounded-lg border border-border p-3">
              <p className="mb-2 text-xs text-ink-muted">{state.label}</p>
              <div className="pointer-events-none">{state.node}</div>
            </div>
          ))}
        </div>

        <div className="mt-6">
          <Label>变体</Label>
          <div className="flex flex-wrap items-center gap-3">
            <Button>
              <Plus className="h-4 w-4" aria-hidden />
              主按钮
            </Button>
            <Button variant="secondary">
              <RotateCcw className="h-4 w-4" aria-hidden />
              次按钮
            </Button>
            <Button variant="ghost">幽灵按钮</Button>
            <Button variant="danger">
              <Trash2 className="h-4 w-4" aria-hidden />
              危险操作
            </Button>
            <Button variant="secondary" loading>
              加载
            </Button>
            <Button variant="ghost" size="icon" aria-label="图标按钮">
              <ArrowRight className="h-4 w-4" aria-hidden />
            </Button>
          </div>
        </div>
      </Section>

      <Section
        id="status"
        title="状态徽标与步骤条"
        description="状态枚举统一映射为图标 + 文案 + 颜色，不使用整块填充。"
      >
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status="success" />
          <StatusBadge status="warn" />
          <StatusBadge status="error" />
          <StatusBadge status="info" />
          <StatusBadge status="neutral" />
          <StatusBadge status="pending" />
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          <div className="rounded-lg border border-border p-5">
            <Label>纵向步骤条</Label>
            <Stepper steps={STEPS} />
          </div>
          <div className="rounded-lg border border-border p-5">
            <Label>步骤条（全部完成）</Label>
            <Stepper
              steps={STEPS.map((step) => ({ ...step, status: 'done' as const }))}
            />
          </div>
        </div>
      </Section>

      <Section
        id="motion"
        title="动效"
        description="只使用 150 / 200 / 250ms 与 cubic-bezier(.2,0,0,1)。系统开启减少动效时自动降级。"
      >
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="rounded-lg border border-border p-5">
            <Label>FadeIn · 250ms</Label>
            <FadeIn key={fadeKey}>
              <div className="rounded-md border border-border px-4 py-3 text-sm text-ink-secondary">
                内容以轻微上移淡入，不抢注意力。
              </div>
            </FadeIn>
            <Button
              variant="secondary"
              size="sm"
              className="mt-4"
              onClick={() => setFadeKey((key) => key + 1)}
            >
              重新播放
            </Button>
          </div>

          <div className="rounded-lg border border-border p-5">
            <Label>StaggerList · 60ms 间隔</Label>
            <StaggerList key={staggerKey} className="space-y-2" itemClassName="block">
              {['论文已解析', '变量映射已确认', '可比性检查通过', '分析结果已保存'].map(
                (text) => (
                  <div
                    key={text}
                    className="rounded-md border border-border px-3 py-2 text-xs text-ink-secondary"
                  >
                    {text}
                  </div>
                ),
              )}
            </StaggerList>
            <Button
              variant="secondary"
              size="sm"
              className="mt-4"
              onClick={() => setStaggerKey((key) => key + 1)}
            >
              重新播放
            </Button>
          </div>

          <div className="rounded-lg border border-border p-5">
            <Label>PulseHighlight · 1.2s</Label>
            <PulseHighlight
              key={pulseKey}
              className="border border-accent-border px-3 py-1.5 text-sm text-accent"
            >
              新增 3 条引用
            </PulseHighlight>
            <Button
              variant="secondary"
              size="sm"
              className="mt-4"
              onClick={() => setPulseKey((key) => key + 1)}
            >
              触发脉冲
            </Button>
          </div>
        </div>
      </Section>

      <Section
        id="async"
        title="异步三态"
        description="所有异步都必须提供骨架屏（loading）、空结果（empty）与错误（原因 + 下一步 + 重试）。这里是真实的 TanStack Query 演示，数据为本地模拟。"
      >
        <div className="rounded-lg border border-border p-5">
          <AsyncStateDemo />
        </div>
      </Section>

      <Section
        id="feedback"
        title="骨架、空态、错误、通知与确认"
        description="组件基本形态；错误态包含原因、下一步、重试与可折叠详情。"
      >
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-lg border border-border p-5">
            <Label>Skeleton · 形状贴合内容</Label>
            <div className="rounded-md border border-border p-4">
              <div className="flex gap-3">
                <Skeleton className="h-10 w-10 shrink-0 rounded-full" />
                <div className="flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-1/3" />
                  <Skeleton className="h-3 w-2/3" />
                  <div className="flex gap-2 pt-1">
                    <Skeleton className="h-5 w-16" />
                    <Skeleton className="h-5 w-20" />
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="rounded-lg border border-border p-5">
            <Label>EmptyState</Label>
            <EmptyState
              icon={FileSearch}
              title="还没有数据集"
              description="上传 CSV 后会自动识别列类型与单位。"
              action={
                <Button
                  size="sm"
                  onClick={() => toast('info', '演示动作', '这里会打开上传 CSV。')}
                >
                  上传 CSV
                </Button>
              }
            />
          </div>

          <div className="rounded-lg border border-border p-5">
            <Label>ErrorState</Label>
            <ErrorDemo />
          </div>

          <div className="rounded-lg border border-border p-5">
            <Label>Toast · 右下角细边框</Label>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => toast('success', '已保存', '分析记录已写入盒子。')}
              >
                成功 Toast
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() =>
                  toast('error', '保存失败', '网络中断，请检查连接后重试。')
                }
              >
                错误 Toast
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => toast('info', '提示', '变量映射只作为建议，需人工确认。')}
              >
                信息 Toast
              </Button>
            </div>
            <div className="mt-5">
              <Label>NetworkBanner · 强制显示</Label>
              <div className="overflow-hidden rounded-md border border-border">
                <NetworkBanner forceVisible />
              </div>
              <p className="mt-2 text-xs text-ink-muted">
                线上由 navigator.onLine 控制，这里强制显示便于验收。
              </p>
            </div>
          </div>
        </div>

        <div className="mt-6 rounded-lg border border-border p-5">
          <div className="flex flex-wrap items-center gap-3">
            <div>
              <Label>ConfirmDialog</Label>
              <p className="text-sm text-ink-secondary">
                打开后确认按钮会进入 loading；错误会在对话框内就地提示。
              </p>
            </div>
            <Button className="ml-auto" onClick={() => setConfirmOpen(true)}>
              打开确认框
            </Button>
          </div>
          <div className="mt-4 flex items-center gap-2 text-xs text-ink-muted">
            <Inbox className="h-4 w-4" aria-hidden />
            确认类操作统一走这个组件，避免各页面各写一套。
          </div>
        </div>

        <ConfirmDialog
          open={confirmOpen}
          onOpenChange={setConfirmOpen}
          title="生成分析结果？"
          description="将使用 1 份数据集与 2 篇论文的已确认映射。不可比的数据不会被合并。"
          confirmLabel="生成分析"
          onConfirm={async () => {
            await new Promise((resolve) => {
              window.setTimeout(resolve, 900);
            });
            toast('success', '已生成', '演示：分析结果已保存到盒子。');
          }}
        />
      </Section>
    </div>
  );
}