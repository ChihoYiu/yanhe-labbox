# 研盒 LabBox · 前端（labbox-web）

研盒的公网 Web 前端：React 18 + TypeScript + Vite + Tailwind + shadcn/ui 模式 + framer-motion + zustand + TanStack Query + React Router + pdfjs-dist（按需加载），最终部署在 Vercel，后端为成员 B 的远端 API。

**当前进度：P15 全局状态与健壮性已接入；P17-FINAL 的可访问性基建、演示模式、路由分包已接入。P9 问答 UI、P13 检查可比性、P14 图表/拟合/保存仍待补。** 业务对象字段按团队交接约定使用 snake_case（见 [docs/DATA-CONTRACT.md](docs/DATA-CONTRACT.md)）；演示流程见 [docs/DEMO-SCRIPT.md](docs/DEMO-SCRIPT.md)，工程约束见 [docs/CONVENTIONS.md](docs/CONVENTIONS.md)。

## 运行

```bash
npm install
npm run dev        # 默认 http://localhost:5173（仅本地开发，代码中不写地址）
npm run typecheck  # tsc --noEmit
npm run build      # typecheck + 产物 dist/
npm run preview    # 本地预览 dist/
npm run analyze    # 打印产物原始 / gzip 体积
npm run size-check # 校验首屏 200KB、单 chunk 300KB、CSS 60KB 预算
```

## 演示模式

`VITE_DEMO_MODE=true` 时强制 `VITE_DATA_SOURCE=mock`：启动幂等 seed 演示盒子、Mock 延迟固定 200–400ms、根字号切到 17px、隐藏数据源徽标 / request_id / 错误码详情与验收入口。用户菜单提供「重置演示数据」；隐藏调试页 `/debug` 可按分组触发论文、CSV、可比性、网络与鉴权异常。具体步骤见 [docs/DEMO-SCRIPT.md](docs/DEMO-SCRIPT.md)。

## 环境变量

API Base 统一从 `src/config/env.ts` 读取，开发默认 `http://localhost:8787`；组件与服务实现都不得自己拼接地址或写死主机。变量在构建时用 zod 校验，格式错误会让 `npm run build` 失败并给出中文原因。

| 变量 | 说明 | 开发 | 预览 | 生产 |
| --- | --- | --- | --- | --- |
| `VITE_API_BASE_URL` | 成员 B 的 API 根地址（缺省 `http://localhost:8787`） | localhost:8787 | localhost:8787 | 由 Vercel 环境变量覆盖 |
| `VITE_DATA_SOURCE` | `mock` / `http` | `http` | `http` | `http` |
| `VITE_DEMO_MODE` | `true` / `false` | `false` | `false` | `false` |
| `VITE_SENTRY_DSN` | 留空则不初始化 Sentry | 空 | 空 | 空 |
| `VITE_AUTH_MODE` | `none` / `bearer` | `none` | `none` | `none` |
| `VITE_MOCK_FAILURE_RATE` | Mock 随机失败率 0–1，仅 mock 生效 | `0` | `0` | `0` |

仓库里的 `.env.production` 只是占位示例，真实 API 域名请在 Vercel 项目设置里配置。

## 服务层

```
组件 → services（src/services/index.ts）→ mock 或 http → http 走 src/lib/api.ts
```

- `src/services/index.ts` 按 `VITE_DATA_SOURCE` 导出唯一 `services`；组件不判断数据源、不直接 `fetch`。
- 七个服务：`auth / boxes / papers / qa / datasets / analyses / uploads`，全部返回 `Promise<ApiResponse<T>>`。
- 字段与状态遵循团队交接约定 [`docs/DATA-CONTRACT.md`](docs/DATA-CONTRACT.md)：`snake_case`、`processing_status` / `review_status`、开放错误码；HTTP 层同时接受 `{request_id, processing_status, data, warnings, error}` 与旧 `{ok, ...}` 两种信封。
- 接口与后端路径写在 `src/services/types.ts`（每条 JSDoc 注明 METHOD / path 与“由成员 B 实现”）。
- `ApiResponse` 成功与失败都带 `meta`（`request_id` / `server_time`），错误码见 `src/contracts/api.ts`。
- 上传两段式：`createUploadTicket({name,size,mime})` → `putToStorage(ticket, file, onProgress)` 直传对象存储；`file_id` 再交给 `datasets.createDataset` 或 `papers.createFromFile` 触发异步解析。
- 论文导入：`papers.createFromText`、`papers.resolveLink` → `papers.createFromLink`（先确认题录再入库）。
- 阅读器：`papers.translateSegment(paper_id, page_number, paragraph_index)` 单段翻译；`papers.getPdfSource(paper_id)` 返回原始 PDF 地址（无原件时 `url=null`，阅读器不显示 PDF 视图）。
- HTTP 超时：普通 30 s、问答 60 s；直传使用 XHR 进度，不设后端超时。

切换后端只需在 Vercel 配好 `VITE_API_BASE_URL`、把 `VITE_DATA_SOURCE` 改成 `http`，页面代码不改。

## 工作台布局

- **顶栏 56px**：Logo、面包屑（盒子 / 资料）、数据源徽标、主题切换、用户菜单；1px 下边框，不填色。
- **三栏**：资料树 280px ⇄ 56px 图标栏；内容区 flex-1（≥1024px 时最小 480px）；Agent 面板 380px ⇄ 48px 竖条。
- **响应式**：`<1280px` Agent 改为右侧抽屉；`<1024px` 资料树改为左侧抽屉；抽屉共用遮罩，Esc 关闭，只允许同时开一个。
- **动效**：折叠/展开宽度 200ms、路由切换中间区 120ms 淡入上移，遵循 `prefers-reduced-motion`；顶栏与外壳不整页闪白。
- **状态**：`src/stores/workspace.ts` 保存侧栏折叠、Agent 开合、当前选中资料、按盒子隔离的已打开标签、演示模式；折叠 / Agent / 演示模式持久化。
- **请求中断**：读接口接收 `AbortSignal`，查询 key 按盒子隔离；切换盒子或离开工作台时取消旧请求，避免串数据。
- 资料树、盒内列表、详情页都有骨架屏、空态与「原因 + 下一步 + 重试」错误态。

## 首页与创建流程

- **顶部**：衬线大标题（两行显式断行，避免窄屏孤字）、一句定位文案、主按钮「新建课题盒子」，演示数据存在时附次要入口「先看演示盒子」。
- **卡片网格**：`sm` 两列、`lg` 三列；白底 `bg-surface` + 1px 边框，hover 阴影加深并上移 2px（150ms，`motion-reduce` 关闭位移）；名称衬线、描述 `line-clamp-2`、统计「论文 N · 数据集 N · 分析 N」等宽数字、页脚最近打开时间。
- **最近打开**：`Box` 契约没有该字段，由 `src/stores/workspace.ts` 的 `lastOpenedByBox` 持久化记录（进入工作台时写入），无记录回退为「最近更新 · updated_at」。
- **创建 Sheet**：右侧滑入，名称必填实时校验（60 字上限）、描述 200 字上限、可勾选演示模板预填；提交最短 300ms loading，成功写入 query 缓存、刷新列表、toast 并跳转 `/box/:id`；失败显示按 `ApiErrorCode` 映射的原因与下一步。
- **空态**：线描文件夹图标 + 引导文案 + 主按钮；空盒子的盒内概览提供「粘贴正文导入论文」，导入后轮询解析状态直至 `completed`。
- **错误态**：`src/lib/api-error-copy.ts` 统一映射 `UNAUTHORIZED` / `FORBIDDEN` / `RATE_LIMITED` 等全部错误码，展示原因、建议与重试，HTTP 失败附带 `request_id`。

## 工作台资料树与标签页

- **分组**：概况 / 论文 / 数据集 / 分析记录 / 笔记（占位）；组标题小号、大写、宽字距，右侧显示数量，空组给一句「暂无…」；笔记组固定可见并标注「占位」。
- **节点**：类型图标 + 单行截断名称 + 右侧状态；解析中显示转环，解析失败显示红叹号并在 tooltip 给出原因，数据集存在 `suggested` 变量映射时显示琥珀点「待核对」。选中项为左侧 2px 强调竖条 + `accent-soft` 淡背景，不使用整行深色块。
- **操作**：hover / focus-within 出现「⋯」，菜单含打开、重命名、移除；重命名走轻量 Dialog（非空校验、字数计数、提交 loading），移除走 destructive ConfirmDialog。移除数据集会级联移除依赖分析并同步关闭对应标签。
- **盒子切换**：`enterBox(box_id)` 在真正切换盒子时清空选中与全部标签，资料树用 `AnimatePresence` 做 150ms 淡出淡入；页面卸载与切换时取消旧盒子的列表 / 映射请求，保证标签不串盒。
- **标签页**：可关闭，关闭当前标签时跳到相邻标签或盒子概览；标签带状态小圆点（加载中 / 失败 / 待核对）；溢出时横向滚动、隐藏滚动条并显示两侧渐隐遮罩，活动标签自动滚入可视区。
- **内容空壳**：`PaperReader`（摘要 + 原文/译文双栏占位、解析失败可重新解析）、`DatasetView`（字段表 + 预览 + 变量映射占位）、`AnalysisView`（指标卡 + 图表占位 + 限制说明）均带骨架、空态与「原因 + 下一步 + 重试」错误态。

## 论文导入（M5）

- **入口**：资料树标题栏「+」→ 上传 PDF / 粘贴文本 / 登记链接；盒子概览空态仍提供「粘贴正文导入论文」直达文本模式。Dialog 内可随时切换三种方式，提交中禁止关闭与切换。
- **上传 PDF**：拖拽区虚线边框，`dragover` 变强调色 + `accent-soft` 淡底；本地先校验空文件 / 20 MB 上限 / 非 PDF 并就地提示。选中后显示文件名、大小与移除按钮；上传链路为 `UploadService.createUploadTicket({name,size,mime})` → `putToStorage(ticket,file,onProgress)` → `PaperService.createFromFile({box_id,file_id,file_name})`，进度是 `h-0.5` 细线 + 百分比，不做大色块。`FILE_TOO_LARGE` / `UNSUPPORTED_TYPE` 给具体上限与格式提示，网络类错误展示「重试上传」。
- **粘贴文本**：多行自适应 Textarea（上限 320px）+ 标题必填 + 可选来源链接（`http(s)` 校验），提交调 `PaperService.createFromText`，入库后进入解析状态卡。
- **登记链接**：输入 URL → `PaperService.resolveLink` 解析标题 / 作者 / 年份，进入可编辑确认表单；只有确认后才调 `PaperService.createFromLink`。解析不到（`NOT_FOUND`）时提示并允许手填标题先登记。
- **成功后**：乐观写入 `papers` 列表与论文详情缓存，再失效 `papers` / `box`；资料树节点播放一次 `animate-pulse-highlight`（环形高亮，1.2s）并自动打开阅读区标签，跳转论文页查看解析状态。
- **Mock 行为**：上传凭证返回指向 `https://mock.labbox.local/object-storage/...` 的假地址；`putToStorage` 按 5% × 20 步、随机 1–3 秒推进后 resolve。PDF / 文本导入的正文明确标注「Mock 解析」，不做假成功。

## 论文阅读器（P7）

- **工具条**：衬线标题、作者 / 年份、解析状态徽标；视图切换（原文 / 译文 / 并排 / PDF，PDF 仅在服务返回原件地址时出现）、三档字号（小 / 中 / 大）、页码下拉跳转、重新解析入口。
- **正文**：按 `Paper.pages[].paragraphs[]` 渲染，每段带稳定 `data-paragraph-id="${page_number}-${paragraph_index}"`；行高 1.75、正文列 `max-w-[68ch]` 居中；页码是段落列左侧的细线小标签，不占正文宽度；长正文用 `content-visibility: auto` 跳过屏外排版。
- **段落操作**：点击段落或选中文字后浮出工具条（翻译本段 / 提问本段 / 引用），从下方 8px 以 150ms 弹入；滚动或 Esc 关闭。翻译本段调用 `PaperService.translateSegment`，译文块左侧 2px 强调细线 + 略浅底，加载中为骨架，完成后逐字淡入（20ms/字，长段落压缩到 1.6s 内），角标「机器翻译 · 可对照原文」可折叠原文；失败展示原因与「重试」。
- **译文 / 并排**：译文视图逐段对应原文，可展开「对照原文」；并排视图左原文右译文，中间 1px 分隔，双列滚动按比例同步，悬停 / 选中同一段落两侧联动高亮。
- **PDF**：`pdfjs-dist` 在进入 PDF 视图时才动态加载，按页生成占位，只渲染当前页 ±1 的 canvas（离开窗口即释放），页码跳转与滚动都会驱动渲染窗口，canvas 淡入过渡。
- **状态**：解析失败在工具条下方显示「正文未完整解析」细条 + `error` / `warnings`，同时保留摘要与重新解析；解析中显示状态条与贴合行高的骨架段落；论文加载中显示标题与正文骨架。
- **Agent 入口**：右下角悬浮「向 Agent 提问」，把当前论文、页码/段落与选中摘录写入 workspace store 的 `agentContext` 并展开 Agent 面板（P9 接入实际问答）。

## 路由

| 路由 | 页面 |
| --- | --- |
| `/` | 首页（盒子列表、新建与空/错误态） |
| `/box/:boxId` | 工作台 · 盒子概览 |
| `/box/:boxId/paper/:paperId` | 论文阅读器（原文 / 译文 / 并排 / PDF） |
| `/box/:boxId/data/:datasetId` | 数据集详情（字段与预览） |
| `/box/:boxId/analysis/:analysisId` | 分析结果（指标与图表占位） |
| `/design-system` | 设计系统 |
| `/services-check` | Mock 服务自检 |
| `/debug` | 调试页：分组触发论文、CSV、可比性、网络与鉴权等异常状态 |
| `*` | 404 |

## Mock 演示数据

`VITE_DATA_SOURCE=mock` 时使用内存数据（刷新恢复种子），演示盒子为 `box-perovskite`「钙钛矿太阳能电池稳定性」：

- 4 篇论文：2 篇可解析、1 篇部分解析（带 warnings）、1 篇扫描件解析失败（`error` / `warnings` 指引“粘贴正文”）
- 2 份 CSV：60% RH / 25 °C（可与文献 2 合并）、85 °C / 20% RH（条件不匹配）
- 4 条 QARecord：completed / partial / failed / 无依据；comparable、needs_confirmation、not_comparable 与两种拟合结果均已预置
- 延迟 200–1200 ms（演示模式自动收紧到 200–400 ms）；随机失败率可配置；上传按 5% × 20 步、1–3 秒推进；论文/数据集/问答状态会按时间推进
- 原始 PDF：`paper-additive` / `paper-moisture` 提供 `public/mock-pdfs/*.pdf` 演示文件（与种子正文对应），仅这两篇可切换 PDF 视图
- 单段翻译：有预置译文时返回 `translated` 分段；否则返回带「（Mock 机器翻译）」前缀的占位译文，不做假成功
- 确定性分支：无关问题返回 `INSUFFICIENT_EVIDENCE`；不可比数据生成分析返回 `INCOMPATIBLE_DATA`

## 隐藏验收路由

| 路由 | 用途 |
| --- | --- |
| `/design-system` | token、字体、阴影、按钮四态、异步三态等基础件 |
| `/services-check` | Mock 服务自检：自动跑 20 项，覆盖全部分支；也可重置数据后重跑 |
| `/debug` | 调试占位：工作台 store 快照、演示盒子入口与收纳快捷操作 |

## 目录

```
src/
  contracts/
    api.ts             # ApiResponse / ApiErrorCode / ApiMeta
    domain.ts          # ProjectBox / Paper / EvidenceSpan / Dataset / QARecord / AnalysisResult ...
  lib/api.ts           # 统一 fetch：BaseURL、request-id、鉴权、超时、错误归一
  services/
    types.ts           # 七个服务接口（交接契约）
    index.ts           # 按 VITE_DATA_SOURCE 选择 mock / http
    mock/              # 演示数据与完整行为
    http/              # METHOD / path 适配
  config/              # 环境变量 schema 与运行时读取
  styles/tokens.css    # 设计 token（亮/暗）、字体、动效
  stores/              # zustand：主题、工作台状态
  hooks/               # useMediaQuery 等
  components/          # 通用组件、布局、工作台三栏
    home/              # BoxCard / CreateBoxSheet / 骨架卡片
    layout/            # AppShell / AppHeader / ContentLayout
    workspace/         # ResourceTree / WorkspaceTabs / AgentPanel / 重命名与确认 Dialog
    box/               # 论文导入（上传 / 文本 / 链接）Dialog 与表单
    paper/             # 阅读器：工具条、原文/译文列、并排、PDF、选中工具条
    dataset/ analysis/  # 数据集与分析详情
  pages/
    box/               # 工作台与论文、数据集、分析详情
    design-system-page.tsx / services-check-page.tsx / debug-page.tsx
```

`public/mock-pdfs/` 存放两篇演示论文的原始 PDF（与种子正文对应），供阅读器 PDF 视图演示。

## 设计约束

- **禁止大面积纯色块**：分层靠 1px 边框、留白、字号字重层级、细线、图标、微动效；淡色底只用于小面积徽标。
- 每个交互元素都要有 hover / focus-visible / disabled / loading 四态。
- 每个异步操作都要有 loading（骨架屏）/ empty / error（原因 + 下一步）三态。
- 只用两档阴影、8/10/12 圆角、4pt 间距、150/200/250ms 与 `cubic-bezier(.2,0,0,1)`。
- 标题 Newsreader + Noto Serif SC，正文 Inter + Noto Sans SC，数字 `tabular-nums`。
- 深色模式由 `.dark` 类驱动，主题存在 zustand `labbox.theme`。

## 交接

接口、Base URL、鉴权头、上传时序、错误码、超时与方法一览都在 [docs/API-CONTRACT.md](docs/API-CONTRACT.md)。契约变更先改 `src/contracts` 与文档，再改页面。
