# LabBox 前端约定

本文件补充 `README.md`，记录跨模块必须遵守的工程约束。日期：2026-11-21。

## 性能预算

| 指标 | 预算 | 校验方式 |
| --- | --- | --- |
| 首屏入口 JS（`index-*.js`） | < 200 KB gzip | `npm run build && npm run size-check` |
| 单个路由 / 依赖 chunk | < 300 KB gzip | 同上 |
| 全局 CSS（`index-*.css`） | < 60 KB gzip | 同上 |
| PDF worker | 不进首屏，按需加载 | 构建产物中为独立 `.mjs` |

- `npm run analyze` 打印全部 JS/CSS 的原始与 gzip 体积。
- 非首页路由必须 `React.lazy` + `Suspense`，fallback 使用 `RouteFallback`（骨架，不闪白）。
- `pdfjs-dist` 只允许在 PDF 视图内 `await import`；后续接入 `recharts` 时同样必须在图表组件内动态 import。
- 首屏依赖新增前先跑一次 `size-check`；超过预算优先拆路由或延后加载，不为减包改业务逻辑。

## Query 缓存分层

| 数据 | staleTime |
| --- | --- |
| ProjectBox 列表 / 概览 | 30s（全局默认） |
| Paper 详情 / 译文 | 60s |
| Dataset 详情 | 60s |
| AnalysisResult | 0（每次进入重新取） |
| PDF 源 / 图表数据 | 5min |

- 全局默认在 `src/lib/query-client.ts`；页面只在需要偏离时覆盖。
- 查询失败重试：不可重试错误 0 次，网络错误 2 次，5xx 1 次；mutation 不重试。

## 可访问性基线

- 新交互元素优先使用 `.focus-ring`（`tokens.css`），或与既有 `focus-visible:ring-2 ring-accent-ring` 保持一致。
- 自绘 Dialog / Drawer 必须使用 `useFocusTrap`：打开聚焦、Tab 循环、Esc 关闭、关闭后焦点返回触发元素。Radix Dialog 已自带，不要重复包。
- 键盘快捷键统一通过 `useShortcut` 注册，由 `ShortcutsProvider` 维护唯一 `keydown` 监听；禁止在组件里散写 `document.addEventListener('keydown')`。
  - `⌘K`：聚焦资料搜索（输入框内也允许）
  - `⌘Enter`：发送（留给 P9）
  - `[` / `]`：切换相邻标签
  - `Esc`：关闭当前浮层；输入框内默认不触发
- 状态徽标必须同时有图标与文案，并提供中文 `aria-label`；不能只靠颜色。
- 骨架屏保留 `aria-hidden` + `aria-busy`；加载容器使用 `role="status"`。
- Toast 错误态使用 `role="alert"`，其余 `role="status"`。
- 文本对比度以 `tokens.css` 为准，正文/次级/弱化文字在亮暗主题下均 ≥ 4.5:1；`tokens.contrast.test.ts` 会拦截回归。
- 新颜色只进 tokens，不在组件里写十六进制。

## 演示模式

- `VITE_DEMO_MODE=true` 时必须 `VITE_DATA_SOURCE=mock`，env 校验会直接报错。
- 演示模式启动调用 `seedDemoData()`（幂等），Mock 延迟固定 200–400ms。
- 技术控件（数据源徽标、request_id、错误码详情、验收路由入口）使用条件渲染隐藏，不用 `display:none`。
- 字号通过 `<html data-font-scale="lg">` + 根 `font-size` 调整，不在组件里改 px。
- 「重置演示数据」必须走 `resetDemoData()`（恢复种子、延迟、调试标记），确认后刷新。
- `/debug` 只允许跳到真实路由或触发真实 Mock 分支；缺少 UI 的状态必须禁用并注明原因。

## 编码约束

- 组件不得直接 `fetch`，一律通过 `src/services`。
- 契约字段保持 snake_case；`error` / `warnings` 的不变量不能破坏。
- 不把 partial 当 failed，也不把局部成功说成整体失败。
