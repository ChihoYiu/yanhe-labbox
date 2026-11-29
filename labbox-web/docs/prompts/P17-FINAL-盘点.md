# P17-FINAL 盘点（可访问性 + 演示模式 + 性能分包）

日期：2026-11-21  
依据：当前工作树 `F:\Qoder\work\Labbox\labbox-web`。`docs/prompts/PREFIX.md` **仍不存在**，本盘点按现有约定执行。  
前置状态：P15 第二步已完成（三态 variants、NetworkBanner、Query 重试策略，118 个测试通过）；P13 第二步 UI、P14 图表与保存、P9 问答 UI 仍未实现，因此演示脚本与问答列表相关项只能记录缺口。

## 1. `VITE_DEMO_MODE` 现在有吗？

有，但只有“开关值”，没有统一 `isDemoMode()`。

- Schema：[env.schema.ts:22](file:///F:/Qoder/work/Labbox/labbox-web/src/config/env.schema.ts#L22) 解析 `'true' | 'false'` 并转 boolean。
- 读取：[env.ts:6](file:///F:/Qoder/work/Labbox/labbox-web/src/config/env.ts#L6)，导出 `env`；同文件只有 `isMockDataSource`，[env.ts:21](file:///F:/Qoder/work/Labbox/labbox-web/src/config/env.ts#L21)，**没有** `isDemoMode`。
- 运行时唯一消费者是 zustand 初始值：[workspace.ts:68](file:///F:/Qoder/work/Labbox/labbox-web/src/stores/workspace.ts#L68) `demoMode: env.VITE_DEMO_MODE`，并持久化到 `labbox.workspace`。
- 现状：`demoMode` 只影响用户菜单勾选状态与 `/debug` 展示，**不影响隐藏技术控件、字号、seed、mock 延迟**。
- 环境文件均已写：`.env.development` / `.env.preview` 为 `true`，`.env.production` 为 `false`。

```ts
// src/config/env.ts:16-21
export const env: EnvConfig = result.env;
export const API_BASE_URL = env.VITE_API_BASE_URL;
export const isMockDataSource = env.VITE_DATA_SOURCE === 'mock';
```

## 2. 现有 seed 演示数据在哪？演示盒子包含什么？

位置：`src/services/mock/seed.ts`（888 行），初始写入 `src/services/mock/state.ts:31` 的 `db`，重置函数 `resetMockDb()` 在 [state.ts:161](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/state.ts#L161)。

演示盒子：`box-perovskite`「钙钛矿太阳能电池稳定性」，[seed.ts:17](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L17)。

| 对象 | 数量 | 状态覆盖 | 位置 |
| --- | --- | --- | --- |
| ProjectBox | 1 | 正常 | [seed.ts:23](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L23) |
| Paper | 3 | completed ×2、failed ×1；**partial 缺失** | [seed.ts:83](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L83) |
| Dataset | 2 | comparable、mismatch | [seed.ts:438](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L438) |
| QARecord | **1** | 仅 partial；completed / failed / 无依据缺失 | [seed.ts:857](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L857) |
| AnalysisResult | 5 | comparability ×3（comparable / needs_confirmation / not_comparable）+ curve_fit + separate_analysis | [seed.ts:680](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L680) |
| TranslationSegment | 6 | — | [seed.ts:134](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L134) |
| EvidenceSpan | 6 | 含 2 条调试用异常片段 | [seed.ts:220](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L220) |
| ExperimentInfo | 2 | — | [seed.ts:237](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L237) |
| VariableMapping | 5 | comparable ×4 + mismatch ×1 | [seed.ts:483](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/seed.ts#L483) |

结论：P16 要求的 `3 Paper（completed/partial/failed）+ 4 QARecord（completed/partial/failed/无依据）` **当前不满足**，需要在 seed 里补 partial 论文与 3 条问答记录；幂等 seed / reset 函数尚未存在（`resetMockDb` 已存在，但无 UI 入口）。

Mock 延迟当前 `200–1200ms`，[config.ts:10](file:///F:/Qoder/work/Labbox/labbox-web/src/services/mock/config.ts#L10)，P16 要求演示态 `200–400ms`，可在演示模式下调用 `configureMock()` 覆盖。

## 3. `/debug` 路由现在注册了吗？占位组件路径？

注册了，但不是 P16 所需的状态触发器页面。

- 路由：[router.tsx:27](file:///F:/Qoder/work/Labbox/labbox-web/src/router.tsx#L27) `{ path: 'debug', element: <DebugPage /> }`，位于 `ContentLayout` 下，**无鉴权/无隐藏条件**。
- 组件：[debug-page.tsx:15](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/debug-page.tsx#L15)。
- 现状：展示 store / mock 配置快照、侧栏与 Agent 开关、6 个 EvidenceLink 调试入口；没有分组状态按钮、没有 localStorage debug flag、没有触发后跳转。
- 首页验收区有可见入口：[home-page.tsx:160](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/home-page.tsx#L160)。

## 4. 顶栏技术性控件清单

| 控件 | 位置 | 演示模式应处理 |
| --- | --- | --- |
| 数据源徽标（mock/http 圆点 + 文本） | [app-header.tsx:132](file:///F:/Qoder/work/Labbox/labbox-web/src/components/layout/app-header.tsx#L132) | 条件渲染隐藏 |
| 用户菜单里的「数据源 · xxx」 | [user-menu.tsx:82](file:///F:/Qoder/work/Labbox/labbox-web/src/components/layout/user-menu.tsx#L82) | 条件渲染隐藏 |
| 用户菜单里的 Mock/远端说明 | [user-menu.tsx:59](file:///F:/Qoder/work/Labbox/labbox-web/src/components/layout/user-menu.tsx#L59) | 保留业务说明，去掉 mock 字样 |
| 首页验收链接（设计系统 / 服务自检 / 调试） | [home-page.tsx:149](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/home-page.tsx#L149) | 条件渲染隐藏 |
| 错误详情中的 `错误码：CODE` | [error-state.tsx:107](file:///F:/Qoder/work/Labbox/labbox-web/src/components/ui/error-state.tsx#L107) | 演示模式隐藏 code |
| 错误详情中的 `request_id` | [paper-reader.tsx:169](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/paper-reader.tsx#L169)、[dataset-view.tsx:72](file:///F:/Qoder/work/Labbox/labbox-web/src/components/dataset/dataset-view.tsx#L72)、[analysis-view.tsx:55](file:///F:/Qoder/work/Labbox/labbox-web/src/components/analysis/analysis-view.tsx#L55)、[home-page.tsx:54](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/home-page.tsx#L54) | 条件渲染隐藏 |
| `/services-check` 数据源徽标与配置区 | [services-check-page.tsx:412](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/services-check-page.tsx#L412) | 隐藏路由入口即可；页面本身保留 |
| `/debug` 全部技术信息 | [debug-page.tsx:31](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/debug-page.tsx#L31) | 隐藏路由入口，但保持可直接访问 |

`route-error-page.tsx` 在非路由响应错误时会展示 `error.stack`，[route-error-page.tsx:20](file:///F:/Qoder/work/Labbox/labbox-web/src/components/layout/route-error-page.tsx#L20)，演示时也应折叠/隐藏。

## 5. 字号全局实现有吗？

没有。当前只有阅读器局部字号：

- `FONT_SIZES = 14 / 16 / 18`：[reader-model.ts:17](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/reader-model.ts#L17)。
- 选择器：[reader-toolbar.tsx:93](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/reader-toolbar.tsx#L93)。
- 全局 CSS 为 [tokens.css](file:///F:/Qoder/work/Labbox/labbox-web/src/styles/tokens.css)，`html` 未设置 `font-size`，也没有 `data-font-scale`；`index.html` 只注入主题类，[index.html:17](file:///F:/Qoder/work/Labbox/labbox-web/index.html#L17)。

结论：P16 的 `<html data-font-scale="lg">` 与 tokens 缩放需要新建；阅读器组件里的 `style={{ fontSize }}` 属于阅读设置，不应被 P16 直接改掉。

## 6. `docs/DEMO-SCRIPT.md` 现在有吗？

没有。`docs/` 只有：

- `API-CONTRACT.md`
- `DATA-CONTRACT.md`
- `prompts/P13-盘点.md`、`P14-盘点.md`、`P15-盘点.md`

同样缺失：`docs/CONVENTIONS.md`、`docs/prompts/PREFIX.md`。

## 7. 现有键盘快捷键系统有吗？

没有集中系统，全部是组件内散写监听：

| 位置 | 键 | 作用 |
| --- | --- | --- |
| [resource-tree.tsx:145](file:///F:/Qoder/work/Labbox/labbox-web/src/components/workspace/resource-tree.tsx#L145) | Esc | 关闭节点菜单 |
| [resource-tree.tsx:275](file:///F:/Qoder/work/Labbox/labbox-web/src/components/workspace/resource-tree.tsx#L275) | Esc | 关闭导入菜单并回到触发按钮 |
| [resource-tree.tsx:992](file:///F:/Qoder/work/Labbox/labbox-web/src/components/workspace/resource-tree.tsx#L992) | Esc | 关闭资料树抽屉 |
| [agent-panel.tsx:111](file:///F:/Qoder/work/Labbox/labbox-web/src/components/workspace/agent-panel.tsx#L111) | Esc | 关闭 Agent 抽屉 |
| [user-menu.tsx:18](file:///F:/Qoder/work/Labbox/labbox-web/src/components/layout/user-menu.tsx#L18) | Esc | 关闭用户菜单 |
| [evidence-link.tsx:72](file:///F:/Qoder/work/Labbox/labbox-web/src/components/common/evidence-link.tsx#L72) | Esc | 关闭引用预览 |
| [selection-toolbar.tsx:41](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/selection-toolbar.tsx#L41) | Esc | 关闭段落工具条 |
| 表单内 `onKeyDown` | Enter / Space | 文件拖拽区键盘触发；**没有 ⌘K、⌘Enter、`[ ]`** |

Radix Dialog 自带 Esc 关闭；除此之外没有快捷键注册层，也没有“输入框内不触发”的统一判断。

## 8. 全站 focus-visible 与 Dialog / Sheet 焦点管理

### focus-visible

- 没有 `.focus-ring` 工具类；统一做法是各处重复 `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ring`。
- 覆盖率较高：按钮、链接、菜单项、阅读工具条、文件拖拽区、Droppable 等均已写出；但仍有直接 `<button>` / `<a>` 需要巡检（见步骤 A）。
- 跳过导航链接已存在：[app-shell.tsx:9](file:///F:/Qoder/work/Labbox/labbox-web/src/components/layout/app-shell.tsx#L9)。
- 颜色 token：`--accent-ring` 在亮/暗主题均有定义，[tokens.css:22](file:///F:/Qoder/work/Labbox/labbox-web/src/styles/tokens.css#L22)、[tokens.css:69](file:///F:/Qoder/work/Labbox/labbox-web/src/styles/tokens.css#L69)。

### Dialog / Sheet

| 组件 | 基础 | 焦点陷阱 | Esc | 焦点返回 |
| --- | --- | --- | --- | --- |
| ConfirmDialog | Radix Dialog | 有 | 有 | Radix 默认有 |
| CreateBoxSheet | Radix Dialog | 有 | 有 | Radix 默认有（另有 `onOpenAutoFocus`） |
| ImportPaperDialog | Radix Dialog | 有 | 有 | Radix 默认有 |
| RenameDialog | Radix Dialog | 有 | 有 | Radix 默认有 |
| DatasetUploadDialog | Radix Dialog | 有 | 有 | Radix 默认有 |
| 资料树抽屉 | framer-motion + `role="dialog"` | **无** | 手写有 | **无** |
| Agent 抽屉 | framer-motion + `role="dialog"` | **无** | 手写有 | **无** |
| NodeMenu / ImportMenu | portal 自定义 | 无（菜单级） | 有 | ImportMenu 有，NodeMenu 无 |
| SelectionToolbar | portal 自定义 | 无 | 有 | 无 |

结论：Radix 部分已达标；自绘抽屉需要补 `<FocusTrap>` 与关闭后焦点返回，NodeMenu/SelectionToolbar 至少应返回触发元素。

## 9. 消息区 / 状态徽标 / 表格 aria 现状

### 消息区

- **P9 问答 UI 不存在**：`AgentPanel` 仍是占位，[agent-panel.tsx:48](file:///F:/Qoder/work/Labbox/labbox-web/src/components/workspace/agent-panel.tsx#L48)，没有消息列表、没有 `aria-live`。
- 现有 `aria-live="polite"`：Toast 容器 [toast.tsx:67](file:///F:/Qoder/work/Labbox/labbox-web/src/components/ui/toast.tsx#L67)、NetworkBanner [network-banner.tsx:33](file:///F:/Qoder/work/Labbox/labbox-web/src/components/ui/network-banner.tsx#L33)、首页骨架 [home-page.tsx:21](file:///F:/Qoder/work/Labbox/labbox-web/src/pages/home-page.tsx#L21)、`async-state-demo` 加载区。

### 状态徽标

- `StatusBadge` 只有可见文案，没有 `aria-label`，[status-badge.tsx:66](file:///F:/Qoder/work/Labbox/labbox-web/src/components/ui/status-badge.tsx#L66)。
- 图标 `aria-hidden`，状态不单靠颜色（图标 + 文案），这点已满足。
- 但调用方有时传英文/类型文案（如分析类型 `curve_fit` 已映射中文；数据源 `mock/http` 直接展示）。P17 要求补中文 `aria-label`。

### 表格

- 字段表与预览表使用 `<th scope="col">`，[dataset-view.tsx:185](file:///F:/Qoder/work/Labbox/labbox-web/src/components/dataset/dataset-view.tsx#L185)、[dataset-view.tsx:227](file:///F:/Qoder/work/Labbox/labbox-web/src/components/dataset/dataset-view.tsx#L227)。
- 没有 `<caption>` / `aria-label`；行内 `review_status` 只有文字「已确认 / 待核对」，没有图标。

### 骨架屏

- `Skeleton` 只有 `aria-hidden`，[skeleton.tsx:88](file:///F:/Qoder/work/Labbox/labbox-web/src/components/ui/skeleton.tsx#L88)，没有 `aria-busy`。
- 只有 `async-state-demo` 的容器写了 `aria-busy="true"`，[async-state-demo.tsx:83](file:///F:/Qoder/work/Labbox/labbox-web/src/components/feature/async-state-demo.tsx#L83)；阅读器、数据集、映射面板的加载容器只有 `role="status"`。

## 10. 生产构建产物与拆包现状

`dist/` 是 2026-11-21 18:21 的旧构建，数字仅作基线：

| 文件 | 原始 | gzip |
| --- | --- | --- |
| `index-HkwlfqAp.js` | 883,419 B | 267,407 B |
| `pdf-CUX7TMSP.js` | 412,415 B | 120,953 B |
| `index-DicpHwhb.css` | 34,293 B | 7,584 B |
| `pdf.worker.min-r-TJsTTt.mjs` | 1,039,207 B | —（worker，按需加载） |

结论：

- 首屏 JS gzip **267KB > 200KB 预算**，且所有页面都在主包。
- 路由 **0 个 lazy**：`router.tsx` 全部静态 import，[router.tsx:5](file:///F:/Qoder/work/Labbox/labbox-web/src/router.tsx#L5)。
- `pdfjs-dist` **已动态 import**：[pdf-view.tsx:39](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/pdf-view.tsx#L39)，仅 PDF 视图加载；worker 用 `?url` 引入。
- `recharts` **尚未被任何源码 import**（依赖已安装），`AnalysisView` 仍是占位，[analysis-view.tsx:141](file:///F:/Qoder/work/Labbox/labbox-web/src/components/analysis/analysis-view.tsx#L141)。等 P14 图表落地时必须在该组件内动态 import。
- 没有 `analyze` / `size-check` 脚本、没有 `manualChunks`，[package.json:6](file:///F:/Qoder/work/Labbox/labbox-web/package.json#L6)、[vite.config.ts:22](file:///F:/Qoder/work/Labbox/labbox-web/vite.config.ts#L22)。

## 11. 阅读区当前渲染策略

- 文本视图：**一次渲染全部页、全部段落**，[text-column.tsx:99](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/text-column.tsx#L99)、[parallel-view.tsx:105](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/parallel-view.tsx#L105)。
- 已做段落级 `[content-visibility:auto] [contain-intrinsic-size:auto_120px]`，但没有页级窗口化。
- PDF 视图：已按 `currentPage ± 1` 渲染，[pdf-view.tsx:131](file:///F:/Qoder/work/Labbox/labbox-web/src/components/paper/pdf-view.tsx#L131)，离屏页用 `aspectRatio` 占位，并通过 IntersectionObserver 更新当前页。
- 结论：P18 的“按页 + 可视区 ±1 页”只完成 PDF 一半，文本/译文/并排三列需要新增页级窗口与等尺寸占位。

## 12. 问答消息列表渲染策略

- 不存在真实消息列表：Agent 面板只有占位文案与禁用的输入框，[agent-panel.tsx:86](file:///F:/Qoder/work/Labbox/labbox-web/src/components/workspace/agent-panel.tsx#L86)。
- `qa-reducer.ts` 与 `use-qa-stream.ts` 已有 P9 数据层，但没有列表组件消费。
- 因此“全渲染 / content-visibility / 虚拟滚动”无从谈起；P17 步骤 C 的问答列表优化需等 P9 UI 落地，或先在 P9 UI 中直接加 `content-visibility:auto`。

## 13. `docs/CONVENTIONS.md` 有无性能预算？

没有该文件。现有性能/设计约束只散落在 `README.md:162` 的“设计约束”与 P15 盘点中，没有预算章节、没有 size 检查脚本。

## 14. Toast / ErrorState / EmptyState / Skeleton 的 aria 现状

| 组件 | 现有 aria | 缺口 |
| --- | --- | --- |
| Toast | 容器 `aria-live="polite"`；每条 `role="status"` | error variant 仍 `role="status"`，应为 `alert`；没有 `aria-atomic` |
| ErrorState | `role="alert"`；详情可展开 | 无 `aria-busy`（重试按钮的 loading 由 Button 提供） |
| EmptyState | 无 role / aria | 需要至少 `role="status"` 或可访问标题关联 |
| Skeleton | `aria-hidden` | 无 `aria-busy`；父容器是否 busy 不一致 |
| NetworkBanner | `role="status"` + `aria-live="polite"` | 已达标 |
| Button | `aria-busy`（loading） | 已达标 |
| StatusBadge | 无显式 aria-label | 需中文状态名 |

## 15. 对比度基线（WCAG 2.1）

按 `tokens.css` 计算：

| 组合 | 对比度 | 结论 |
| --- | --- | --- |
| 亮色 `ink` / `bg` | 16.74:1 | 通过 |
| 亮色 `ink-secondary` / `bg` | 7.30:1 | 通过 |
| **亮色 `ink-muted` / `bg`** | **2.41:1** | **不通过** |
| **亮色 `ink-muted` / `surface`** | **2.52:1** | **不通过** |
| 暗色 `ink` / `bg` | 17.82:1 | 通过 |
| 暗色 `ink-secondary` / `bg` | 7.71:1 | 通过 |
| **暗色 `ink-muted` / `bg`** | **4.05:1** | **不通过（略低）** |
| 亮色 accent / accent-soft | 5.03:1 | 通过 |
| 亮色 success / success-soft | 4.79:1 | 通过 |
| 亮色 warn / warn-soft | 4.84:1 | 通过 |
| 亮色 error / error-soft | 5.91:1 | 通过 |
| 暗色 accent / surface | 6.39:1 | 通过 |
| 暗色 success / surface | 10.49:1 | 通过 |
| 暗色 warn / surface | 10.94:1 | 通过 |
| 暗色 error / surface | 6.61:1 | 通过 |

结论：状态色均达标；**`--text-muted` 是唯一不达标项**（亮 2.41、暗 4.05）。P17 步骤 A 只改 tokens：亮色 muted 建议压到 `#78716c` 附近，暗色 muted 建议提到 `#a8a29e`，改完重新计算并抽检 `text-ink-muted` 的所有用途（提示、元信息、占位符）。

## 16. 额外发现 / 阻塞项

1. **P15 步骤 2 已闭合**：`npm run typecheck` 通过，`npm test` 15 个文件 118 个用例全绿；步骤 3（弱网/边界走查文档）仍未做。
2. **P13 第二步缺失**：`DatasetMappingPanel` 的「下一步：检查可比性」仍是 toast + `TODO(P13)`，[dataset-mapping-panel.tsx:158](file:///F:/Qoder/work/Labbox/labbox-web/src/components/dataset/dataset-mapping-panel.tsx#L158)。演示脚本无法走到“检查 → 拟合 → 保存”。
3. **P14 缺失**：图表、拟合确认、分析保存均无，`AnalysisView` 只是结果占位。
4. **P9 UI 缺失**：无消息列表、无提问框、无引用渲染，演示脚本“提问看引用 / 追问无依据”无法真实走通。
5. **P16 seed 覆盖不足**：见第 2 节；需补 partial 论文与 4 条问答，并保证幂等 seed / reset。
6. **P15 遗留一处自写错误块**：`CreateBoxSheet` 提交失败仍是自定义 `role="alert"` 深色块，[create-box-sheet.tsx:218](file:///F:/Qoder/work/Labbox/labbox-web/src/components/home/create-box-sheet.tsx#L218)；`DatasetUploadDialog` 失败块同理，[dataset-upload-dialog.tsx:241](file:///F:/Qoder/work/Labbox/labbox-web/src/components/dataset/dataset-upload-dialog.tsx#L241)。按 P15 规则应在三态组件收口时替换，但不属于 P17 新范围，先记录。
7. **`docs/prompts/PREFIX.md` 缺失**：P17 开头要求遵守它，实施前需要补或在盘点中明确沿用现有约定。
8. **`/debug` 可见入口**：首页验收区把 `/debug` 暴露给演示观众，P16 应改为演示模式条件渲染。

## 17. 实施顺序结论

- 步骤 A 可直接开工：focus-ring、FocusTrap、useShortcuts、ARIA 基线、对比度 token 修正均不依赖 P9/P13/P14。
- 步骤 B 的 seed 与 `/debug` 可独立完成；但 DEMO-SCRIPT 中“检查 / 拟合 / 保存 / 提问引用”路径需要标注为“待 P13/P14/P9 UI 接入”，不能写成已可演示。
- 步骤 C 的路由 lazy、pdfjs 已有动态 import、文本页窗口化可做；recharts 动态 import 与问答列表优化需等对应 UI 落地后再验收。
