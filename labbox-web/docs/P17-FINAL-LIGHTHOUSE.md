# P17-FINAL Lighthouse 与收口记录

日期：2026-11-21  
构建：`npx vite build --mode preview`（mock + demo），本地 `vite preview`，Lighthouse 13（Chrome headless，移动端默认节流）。

## 构建体积

| 资源 | gzip |
| --- | --- |
| 首屏入口 `index-*.js` | 194.5 KB |
| 全局 CSS | 7.7 KB |
| PDF 依赖 `pdf-*.js` | 121.3 KB（按需） |
| PDF worker | 1.0 MB（按需） |
| Sentry `esm-*.js` | 128.1 KB（有 DSN 时才加载） |

`npm run size-check` 通过：入口 < 200 KB、单 chunk < 300 KB、CSS < 60 KB。

## Lighthouse 结果

| 分类 | 分数 |
| --- | --- |
| Performance | **86** |
| Accessibility | **100** |
| Best Practices | **81** |
| SEO | **100** |

指标：FCP 3.0s / LCP 3.4s / TBT 50ms / CLS 0.003 / Speed Index 3.0s。

说明：

- Best Practices 唯一扣分项是 `is-on-https`，因为本地预览是 `http://localhost:4173`，不是应用问题。
- 首轮 Lighthouse 为 67 分，原因是 Google Fonts 阻塞渲染 + 本机 Kaspersky 扩展注入脚本；把字体样式改为非阻塞加载、并在无扩展的 headless 环境复测后升到 86。
- FCP/LCP 仍受 `fonts.gstatic.com` 在本机 3–13s 的响应影响；生产环境可通过自托管字体进一步优化，但不属于本次范围。
- 首屏入口已从 267 KB 降到 194.5 KB：非首页路由全部 `React.lazy`，Sentry 改为按 DSN 动态加载。

## 浏览器巡检（preview，demo 模式，视口 522×?）

| 检查项 | 结果 |
| --- | --- |
| `<html data-font-scale="lg">` | 通过，根字号 17px |
| 顶栏数据源徽标 | demo 下已隐藏 |
| 首页验收入口（设计系统 / 服务自检 / 调试） | demo 下已隐藏 |
| 资料树 `⌘K`（Ctrl+K） | 窄屏下打开抽屉并聚焦「搜索盒内资料」 |
| 抽屉 Tab / Esc | Tab 保持在 dialog 内；Esc 关闭；通过快捷键打开时焦点回到 body |
| 部分解析论文 | 显示「正文不完整」与两条 warnings |
| 解析失败论文 | 显示原因与重试，不显示错误码 / request_id |
| CSV debug 触发 | 跳到真实数据集页并自动打开上传框，显示 CSV 编码错误 |
| 401 debug 触发 | 资料树显示「登录状态已失效」，技术详情隐藏 |
| 断网 / 恢复 | 顶部横幅与恢复 toast 均出现 |
| `[` / `]` 切换标签 | 两个标签间正确切换 |
| console error / warn | 0 |

## 仍未收口的部分

- P9 问答列表、P13 检查可比性、P14 图表/拟合确认/保存尚未接入；`/debug` 中相关按钮为禁用并注明原因，DEMO-SCRIPT 标了暂停点。
- 阅读区目前只有 PDF 视图按 `currentPage ± 1` 渲染；文本/译文/并排仍一次渲染全部页，已保留段落级 `content-visibility:auto`。页级窗口化待 P13/P14 主流程稳定后再做。
- `recharts` 尚未进入源码，因此没有可拆的图表 chunk；P14 落地时必须在图表组件内 `await import`。
- P15 步骤 3（弱网 + 边界走查文档）仍受 P13/P14/P9 UI 缺失阻塞。
