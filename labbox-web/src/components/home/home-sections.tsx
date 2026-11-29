import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  LineChart,
  Plus,
  ScanSearch,
  Table2,
  type LucideIcon,
} from 'lucide-react';
import { Button } from '@/components/ui/button';

const PRINCIPLES = [
  {
    index: '01',
    title: '证据先行',
    body: '每条结论都固定到原文段落、数据行或分析记录，引用可以一键回跳。',
    tone: 'var(--spectrum-1)',
  },
  {
    index: '02',
    title: '条件对齐',
    body: '单位、样本、老化条件与方法先对齐再比较，相似不等于可比。',
    tone: 'var(--spectrum-2)',
  },
  {
    index: '03',
    title: '边界明确',
    body: '合并还是分开分析，由可比性检查给出边界，结论写明适用范围。',
    tone: 'var(--spectrum-3)',
  },
  {
    index: '04',
    title: '全程留痕',
    body: '导入、映射、检查与生成都留下记录，研究过程随时可以复查。',
    tone: 'var(--spectrum-4)',
  },
] as const;

const CAPABILITIES: {
  index: string;
  label: string;
  title: string;
  body: string;
  tone: string;
  icon: LucideIcon;
}[] = [
  {
    index: '01',
    label: 'Reading',
    title: '论文阅读与回跳',
    body: '原文、译文、并排与 PDF 四种视图，引用段落可直接定位回原文。',
    tone: 'var(--spectrum-1)',
    icon: BookOpen,
  },
  {
    index: '02',
    label: 'Dataset',
    title: '数据映射与校验',
    body: 'CSV 自动识别行列结构，变量角色、单位与条件映射到统一口径。',
    tone: 'var(--spectrum-2)',
    icon: Table2,
  },
  {
    index: '03',
    label: 'Comparability',
    title: '可比性检查',
    body: '逐项检查含义、单位、条件、方法与样本量，给出可否合并的判断。',
    tone: 'var(--spectrum-3)',
    icon: ScanSearch,
  },
  {
    index: '04',
    label: 'Analysis',
    title: '分析记录',
    body: '合并拟合或分开分析，指标、图表、限制与证据链接一并留档。',
    tone: 'var(--spectrum-4)',
    icon: LineChart,
  },
];

export function StatementBand() {
  return (
    <section
      aria-label="研究原则"
      className="relative overflow-hidden"
    >
      <div className="lab-grid pointer-events-none absolute inset-0 opacity-25" aria-hidden />
      <div className="relative mx-auto max-w-6xl px-4 py-16 sm:px-6 lg:py-24">
        <p className="lab-kicker">Evidence standard</p>
        <blockquote className="mt-5 max-w-4xl">
          <p className="font-serif text-[clamp(1.95rem,4.2vw,3.5rem)] font-light leading-[1.14] tracking-[-0.03em] text-ink">
            先把条件对齐，
            <br className="hidden sm:block" />
            再决定能不能合并。
          </p>
          <footer className="lab-mono mt-6 text-[10px] uppercase tracking-[0.16em] text-ink-muted">
            —— 研盒的默认判断顺序
          </footer>
        </blockquote>
        <span className="lab-spectrum-line mt-8 block h-px w-40" aria-hidden />
      </div>
    </section>
  );
}

export function MethodSection() {
  return (
    <section id="method" className="scroll-mt-20">
      <div className="mx-auto w-full max-w-6xl px-4 py-16 sm:px-6 lg:py-24">
        <div className="grid gap-8 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-16">
          <div>
            <p className="lab-kicker">Method · 研究方法</p>
            <h2 className="mt-4 font-serif text-3xl tracking-[-0.03em] text-ink sm:text-4xl">
              证据如何成为结论。
            </h2>
          </div>
          <p className="lab-measure self-end text-[15px] leading-7 text-ink-secondary">
            研盒不替你下结论，只把结论的前提摊开：文献说了什么、数据怎么对齐、条件是否一致、分析边界在哪里。
          </p>
        </div>

        <div className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2">
          {PRINCIPLES.map((item) => (
            <article
              key={item.index}
              className="lab-lift -mx-3 border-t-2 px-3 pb-4 pt-5 transition-colors duration-fast ease-out hover:bg-paper-2/60"
              style={{ borderColor: item.tone }}
            >
              <div className="flex items-baseline gap-3">
                <span className="lab-mono text-[10px] uppercase tracking-[0.16em] text-ink-muted">
                  {item.index}
                </span>
                <h3 className="font-serif text-xl leading-tight text-ink">{item.title}</h3>
              </div>
              <p className="mt-2 text-sm leading-6 text-ink-secondary">{item.body}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

export function CapabilitySection() {
  return (
    <section>
      <div className="mx-auto w-full max-w-6xl px-4 py-16 sm:px-6 lg:py-24">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="lab-kicker">Workbench · 工作台</p>
            <h2 className="mt-4 font-serif text-3xl tracking-[-0.03em] text-ink sm:text-4xl">
              一个盒子里的四件事。
            </h2>
          </div>
          <p className="lab-mono max-w-xs pb-1 text-[10px] uppercase leading-5 tracking-[0.12em] text-ink-muted">
            Read · Map · Compare · Record
          </p>
        </div>

        <div className="mt-10 grid grid-cols-1 gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-2">
          {CAPABILITIES.map((item) => {
            const Icon = item.icon;
            return (
              <article
                key={item.index}
                className="lab-lift group relative bg-bg p-6 transition-colors duration-fast ease-out hover:bg-paper-2/70 lg:p-8"
              >
                <span
                  className="absolute inset-x-0 top-0 h-0.5 origin-left scale-x-0 transition-transform duration-500 ease-out group-hover:scale-x-100"
                  style={{ background: item.tone }}
                  aria-hidden
                />
                <div className="flex items-center justify-between gap-4">
                  <span className="lab-mono text-[10px] uppercase tracking-[0.16em] text-ink-muted">
                    {item.index} / {item.label}
                  </span>
                  <Icon
                    className="h-4 w-4 transition-transform duration-base ease-out group-hover:-translate-y-0.5"
                    style={{ color: item.tone }}
                    strokeWidth={1.5}
                    aria-hidden
                  />
                </div>
                <h3 className="mt-6 font-serif text-2xl leading-tight tracking-[-0.02em] text-ink">
                  {item.title}
                </h3>
                <p className="mt-2 text-sm leading-6 text-ink-secondary">{item.body}</p>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function ClosingCta({
  onCreate,
  demoHref,
  demoLabel = '打开演示盒子',
  showCreate = true,
}: {
  onCreate: () => void;
  demoHref?: string;
  demoLabel?: string;
  showCreate?: boolean;
}) {
  return (
    <section>
      <div className="mx-auto w-full max-w-6xl px-4 py-16 sm:px-6 lg:py-20">
        <div className="lab-lift relative overflow-hidden rounded-xl border border-border bg-surface px-6 py-10 sm:px-10 lg:px-14 lg:py-14">
          <div className="lab-grid pointer-events-none absolute inset-0 opacity-30" aria-hidden />
          <div className="relative max-w-2xl">
            <p className="lab-kicker">Start</p>
            <h2 className="mt-4 font-serif text-3xl tracking-[-0.03em] text-ink sm:text-4xl">
              从一个课题盒子开始。
            </h2>
            <p className="mt-3 max-w-xl text-sm leading-6 text-ink-secondary">
              先放进一篇论文，再补数据与分析。盒子会替你记住每一步的依据。
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-3">
              {showCreate ? (
                <Button size="lg" onClick={onCreate}>
                  <Plus className="h-4 w-4" aria-hidden />
                  新建课题盒子
                </Button>
              ) : null}
              {demoHref ? (
                <Button size="lg" variant="secondary" asChild>
                  <Link to={demoHref}>
                    {demoLabel}
                    <ArrowRight className="h-4 w-4" aria-hidden />
                  </Link>
                </Button>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}