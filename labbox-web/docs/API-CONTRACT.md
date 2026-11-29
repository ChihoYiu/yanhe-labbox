# 研盒 LabBox · API 交接契约

面向成员 B。前端已按本文档实现 `src/services`（Mock + HTTP 两套），后端只需按 **METHOD / 路径 / 字段** 实现，前端不改页面。

> **2026-11-20 起字段约定以 [`docs/DATA-CONTRACT.md`](DATA-CONTRACT.md) 为准**：所有 JSON 字段使用 `snake_case`，状态统一为 `processing_status`（`queued | processing | completed | partial | failed`）与 `review_status`（`pending | confirmed | needs_review`）。本文档中的 METHOD / 路径 / 动作语义保持不变；对象字段与旧 camelCase 表格不一致时，以 DATA-CONTRACT 为准。

- 契约类型：`src/contracts/api.ts`（返回信封）、`src/contracts/domain.ts`（业务模型）
- 服务接口：`src/services/types.ts`
- HTTP 适配：`src/services/http/*.ts`
- Mock：`src/services/mock/*`（`VITE_DATA_SOURCE=mock` 时生效）

## 1. Base URL 与请求约定

| 项 | 约定 |
| --- | --- |
| Base URL | `VITE_API_BASE_URL`，开发默认 `http://localhost:8787`；若后端挂在 `/api` 下，把 Base URL 配成 `http://host:8787/api` |
| 读取位置 | `src/config/env.ts` → `API_BASE_URL`，组件禁止直接读环境变量或拼接地址 |
| 路径风格 | `/{resource}`、`/{resource}/{id}`、`/boxes/{box_id}/{resource}`，全部 `snake_case` 字段 |
| 请求头 | `Accept: application/json`；JSON 请求带 `Content-Type: application/json` |
| 请求 ID | 前端每次请求发送 `X-Request-Id: <uuid>`；后端可在信封 `request_id` 回传，未回传时前端使用请求头值 |
| 时间 | ISO 8601 字符串（UTC），例如 `2026-11-18T10:05:00.000Z` |
| 空值 | 未知/未解析字段用 `null`，数组无条目用 `[]`，不要用空字符串占位 |
| 乱序/分页 | 当前接口返回全量数组，暂不分页；列表按 `created_at` 升序（问答按时间升序） |

## 2. 鉴权

- `VITE_AUTH_MODE=none`：演示模式，不发送鉴权头。
- `VITE_AUTH_MODE=bearer`：前端从 `localStorage['labbox.auth.token']` 读取令牌并发送：

```
Authorization: Bearer <token>
```

- 令牌失效返回 `401 + { request_id, processing_status: "failed", error: { code: "UNAUTHORIZED", ... } }`；前端提示重新登录，不自动重试。
- `AuthService.getSession()` 对应 `GET /me`，返回 `SessionInfo`；未登录也返回成功，`authenticated=false`。
- 不在前端存 refresh token；如需刷新由 B 决定并同步更新本节。

## 3. 返回信封

前端 HTTP 层同时接受两种信封：

1. **交接约定信封（推荐）**：`{ request_id, processing_status, data, warnings, error }`，见 `docs/DATA-CONTRACT.md` 第 10 节。
2. 兼容旧信封：`{ ok, data | error, meta: { request_id, server_time }, warnings? }`。

```ts
// src/contracts/api.ts（前端内部解包后的结构）
type ApiErrorCode = KnownApiErrorCode | (string & {}); // 错误码为开放集合

interface ApiMeta { request_id: string; server_time: string }

type ApiResponse<T> =
  | { ok: true;  data: T; meta: ApiMeta; warnings?: string[] }
  | { ok: false; error: { code: ApiErrorCode; message: string; details?: Record<string, unknown> | null; retryable: boolean }; meta: ApiMeta; warnings?: string[] };
```

成功示例（交接信封）：

```json
{
  "request_id": "8f2c…",
  "processing_status": "completed",
  "data": { "id": "box-perovskite", "name": "钙钛矿太阳能电池稳定性" },
  "warnings": [],
  "error": null
}
```

部分成功：`processing_status: "partial"`，`warnings` 必须说明缺失范围；`failed` 时 `data: null` 并返回 `error`。
`processing/queued` 且 `data: null` 时，前端会按「后端仍在处理」提示并允许重试，不会把空结果当成功。

失败示例（`ErrorInfo`）：

```json
{
  "request_id": "8f2c…",
  "processing_status": "failed",
  "data": null,
  "warnings": [],
  "error": {
    "code": "INCOMPATIBLE_DATA",
    "message": "数据条件不一致，不能合并拟合。请改为分开分析。",
    "details": null,
    "retryable": false
  }
}
```

**HTTP 状态约定**

| 场景 | HTTP | body |
| --- | --- | --- |
| 成功 | 200 / 201 | `ok: true` |
| 业务分支（证据不足、数据不可比） | 200 | `ok: false`（前端展示为提示/下一步，不是系统故障） |
| 鉴权 / 权限 / 资源不存在 | 401 / 403 / 404 | `ok: false` |
| 校验类（解析失败、文件过大、类型不支持） | 422 / 413 / 415 | `ok: false` |
| 限流 / LLM 超时 / 服务异常 | 429 / 504 / 500 | `ok: false` |

前端 `apiFetch` 同时接受「2xx + envelope」和「非 2xx + envelope」；若后端返回裸数据，前端会包装为成功响应，但**请不要依赖这个兜底**。

## 4. 超时与取消

| 操作 | 前端超时 |
| --- | --- |
| 普通查询 / 变更 | 30 s（`API_TIMEOUTS.default`） |
| 问答 `POST /boxes/{box_id}/qa` | 60 s（`API_TIMEOUTS.qa`） |
| 直传对象存储 | 不设后端超时；由 XHR 进度与浏览器网络层控制 |

- 读接口在前端通过 `ServiceRequestOptions.signal` 接收 `AbortSignal`：切换盒子、离开页面或查询失效时取消未完成请求。
- 取消是客户端行为，后端无需返回错误 envelope；连接断开即可停止后续处理。
- 组件卸载会 abort 请求（`AbortError` 会继续抛出，页面据此忽略）。
- 超时 / 网络失败在前端统一映射为 `INTERNAL` + `retryable: true`（服务端错误码表没有单独的 `NETWORK/TIMEOUT`），文案由客户端提供。
- `UploadTicket.expiresAt` 之后禁止直传；默认有效期建议 15 分钟。

## 5. 上传时序（两段式，直传对象存储）

```mermaid
sequenceDiagram
  participant FE as 前端
  participant API as 后端 API
  participant OS as 对象存储

  FE->>API: POST /uploads/tickets {file_name, size, mime}
  API-->>FE: UploadTicket {upload_url, file_id, expires_at, max_bytes, allowed_mime}
  FE->>OS: PUT uploadUrl（文件本体，XHR 进度回调）
  OS-->>FE: 2xx（可返回 {file_id}，空响应时用 ticket.file_id）
  FE->>API: POST /boxes/{box_id}/datasets {file_id, file_name, name?}
  API-->>FE: Dataset {processing_status: "queued", ...}
  loop 轮询（建议 1.5–2 s）
    FE->>API: GET /datasets/{dataset_id}
    API-->>FE: Dataset {processing_status: "queued" | "processing" | "completed" | "failed"}
  end
```

约束：

- `maxBytes` 建议 20 MB；`allowedMime` 至少包含 `text/csv`、`application/pdf`。超限/不支持分别返回 `FILE_TOO_LARGE` / `UNSUPPORTED_TYPE`。
- 直传请求**不经过后端 API**，因此不带 `Authorization` 与 `X-Request-Id`；安全由预签名 URL 的有效期与权限控制。
- 直传成功后只把 `file_id` 交给后端，后端负责异步解析；前端在 `Dataset.processing_status === 'completed'` 后才允许变量映射与可比性检查。
- 论文异步解析同理：`POST /boxes/{box_id}/papers/file`、`POST /boxes/{box_id}/papers/text`、`POST /papers/{paper_id}/reparse` 返回后，轮询 `GET /papers/{paper_id}` 直到 `processing_status` 变为 `completed`、`partial` 或 `failed`。
- 上传论文与上传数据集共用 `/uploads/tickets` 与直传流程；`file_id` 分别交给 `papers/file` 或 `datasets`。
- 链接登记先调 `POST /papers/resolve-link` 获取题录；后端无法识别时返回 `NOT_FOUND`，前端允许用户手动填写标题、作者与年份后调 `papers/link`。

## 6. 异步状态与轮询

| 对象 | 状态字段 | 前端行为 |
| --- | --- | --- |
| `Paper` | `processing_status: queued → processing → completed \| partial \| failed` | 轮询 `GET /papers/{id}`；`failed/partial` 展示 `error` / `warnings` 与「粘贴正文重新导入」 |
| `Dataset` | `processing_status: queued → processing → completed \| partial \| failed` | 轮询 `GET /datasets/{id}`；未 `completed` 时禁用映射/可比性 |
| `QARecord` | `processing_status: queued → processing → completed \| partial \| failed` | `POST qa` 返回记录后轮询 `GET .../qa/messages`，按记录 id 更新 |
| `TranslationSegment` | `status: pending → translated \| failed` | 翻译请求完成后按 paper 拉取；未完成的分段显示 pending |

轮询建议间隔 1.5–2 s，页面卸载即停止；Mock 使用同一套状态字段，前端无需分支。

## 7. 错误码表

| code | 建议 HTTP | retryable | 触发场景 | 前端下一步 |
| --- | --- | --- | --- | --- |
| `UNAUTHORIZED` | 401 | false | 未登录 / token 过期 / 上传凭证过期 | 重新登录或重新获取上传凭证 |
| `FORBIDDEN` | 403 | false | 无权访问该盒子/文件 | 提示切换账号或联系所有者 |
| `NOT_FOUND` | 404 | false | 盒子、论文、数据集、分析不存在 | 返回列表刷新 |
| `PARSE_FAILED` | 422 | false | PDF 解析失败，操作依赖正文 | 展示 `error`，引导“粘贴正文”或重试解析 |
| `FILE_TOO_LARGE` | 413 | false | 文件超过 `maxBytes` | 提示上限，要求压缩/换文件 |
| `UNSUPPORTED_TYPE` | 415 | false | 非 CSV/PDF 或空文件 | 提示支持的类型 |
| `LLM_TIMEOUT` | 504 | true | 模型超时 | 显示重试，允许缩小问题范围 |
| `INSUFFICIENT_EVIDENCE` | 200 | false | 盒内证据不足 | 不崩溃，提示换问题或补充文献 |
| `INCOMPATIBLE_DATA` | 200 | false | 条件/单位不可合并 | 展示原因，只提供分开分析 |
| `RATE_LIMITED` | 429 | true | 频率限制 | 提示稍后重试（可带退避） |
| `INTERNAL` | 500 | true | 服务异常；客户端网络/超时也归此类 | 显示“原因 + 重试” |

`retryable` 由后端给出；前端只对 `retryable: true` 展示重试按钮。

## 8. 方法一览

### AuthService

| METHOD | Path | 请求 | 响应 `data` | 说明 |
| --- | --- | --- | --- | --- |
| GET | `/me` | — | `SessionInfo` | 当前会话，未登录也 200 |
| POST | `/auth/logout` | — | `null` | 清除会话 |

### BoxService

| METHOD | Path | 请求 | 响应 `data` |
| --- | --- | --- | --- |
| GET | `/boxes` | — | `Box[]` |
| GET | `/boxes/{box_id}` | — | `Box` |
| POST | `/boxes` | `{ name, description }` | `Box` |

### PaperService

| METHOD | Path | 请求 | 响应 `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/papers` | — | `Paper[]` |
| GET | `/papers/{paper_id}` | — | `Paper` |
| GET | `/papers/{paper_id}/translations?page={n}` | 可选 `page` | `TranslationSegment[]` |
| POST | `/papers/{paper_id}/translate` | — | `TranslationSegment[]` |
| POST | `/papers/{paper_id}/translate-segment` | `{ page_number, paragraph_index }` | `TranslationSegment`（单段翻译，阅读器按段请求） |
| GET | `/papers/{paper_id}/pdf` | — | `PaperPdfSource { url \| null, page_count \| null }`（无原件时 `url=null`） |
| GET | `/papers/{paper_id}/experiment` | — | `ExperimentInfo` |
| GET | `/boxes/{box_id}/evidence` | — | `EvidenceSpan[]` |
| GET | `/evidence/{evidence_id}` | — | `EvidenceSpan`（单条引用；404 返回 `NOT_FOUND`） |
| POST | `/boxes/{box_id}/papers/file` | `{ file_id, file_name }` | `Paper`（`processing_status=processing`） |
| POST | `/boxes/{box_id}/papers/text` | `{ title, text, sourceUrl? }` | `Paper`（`processing_status=processing`） |
| POST | `/papers/resolve-link` | `{ url }` | `PaperLinkMetadata`（`title / authors / year / sourceUrl`） |
| POST | `/boxes/{box_id}/papers/link` | `{ url, title, authors, year }` | `Paper`（登记链接，`pages` 可为空） |
| POST | `/papers/{paper_id}/reparse` | — | `Paper`（`processing_status=processing`） |
| PATCH | `/papers/{paper_id}` | `{ title }` | `Paper`（资料树重命名） |
| DELETE | `/papers/{paper_id}` | — | `null`（同时清理译文、证据、实验信息与映射） |

### QaService

| METHOD | Path | 请求 | 响应 `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/qa/messages` | — | `QARecord[]`（升序） |
| POST | `/boxes/{box_id}/qa` | `{ question, answer_type? }` | `QARecord`（初始 `processing_status=processing`） |

`answer_type`: `box_qa | translation | paper_summary | experiment_extraction | paper_comparison | data_question`，可省略，由后端推断。

`QARecord.error` 使用共享 `ErrorInfo`，**只在 `processing_status="failed"` 时非空**；`partial` 的缺失说明放 `warnings: string[]`（前端当前按可选字段前向兼容，缺失时用兜底文案）。

`EvidenceSpan` 定位口径：`page_start` 存在时，`paragraph_index` 为**该页内**段落序号（0 开始）；跨页片段以 `page_start` 落点，`page_end` 只用于展示页码范围。

### DatasetService

| METHOD | Path | 请求 | 响应 `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/datasets` | — | `Dataset[]` |
| GET | `/datasets/{dataset_id}` | — | `Dataset` |
| GET | `/datasets/{dataset_id}/mappings` | — | `VariableMapping[]` |
| POST | `/datasets/{dataset_id}/mappings` | `SaveVariableMappingInput`（无 `id`，同列 upsert） | `VariableMapping` |
| PATCH | `/mappings/{mapping_id}` | `SaveVariableMappingInput`（带 `id` 时剔除） | `VariableMapping` |
| POST | `/boxes/{box_id}/datasets` | `{ file_id, file_name, name? }` | `Dataset`（`processing_status=queued`） |
| POST | `/datasets/{dataset_id}/compatibility` | `{ box_id, paper_ids }` | `CompatibilityResult` |
| GET | `/compatibility/{compatibilityId}` | — | `CompatibilityResult` |
| PATCH | `/datasets/{dataset_id}` | `{ file_name }` | `Dataset`（资料树重命名） |
| DELETE | `/datasets/{dataset_id}` | — | `null`（同时清理映射、可比性结论与依赖分析） |

`VariableMapping.status`: `suggested | confirmed | rejected`（PATCH 只允许这三个值）。

### AnalysisService

| METHOD | Path | 请求 | 响应 `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/analyses` | — | `AnalysisResult[]`（仅返回已保存进盒子的分析） |
| GET | `/analyses/{analysis_id}` | — | `AnalysisResult` |
| POST | `/boxes/{box_id}/analyses` | `{ analysis_type, dataset_id, paper_ids, compatibility_id?, source_analysis_id? }` | `AnalysisResult`（通用创建；可比性检查返回三态结果） |
| POST | `/analyses/{analysis_id}/comparability-confirmation` | `{ confirmed_dimensions: CompatibilityDimension[] }` | `AnalysisResult` |
| POST | `/analyses/{analysis_id}/save-to-box` | — | `AnalysisResult`（写入资料树「分析记录」，幂等） |
| PATCH | `/analyses/{analysis_id}` | `{ method }` | `AnalysisResult`（资料树重命名） |
| DELETE | `/analyses/{analysis_id}` | — | `null` |

当 `compatibility.level !== 'comparable'` 时，拟合类 `POST /analyses` 返回 `INCOMPATIBLE_DATA`，不要返回强行合并的结果。可比性检查本身必须允许创建 `not_comparable` 结果，只阻断后续跨数据拟合。

### UploadService

| METHOD | Path | 请求 | 响应 `data` |
| --- | --- | --- | --- |
| POST | `/uploads/tickets` | `{ file_name, size, mime }` | `UploadTicket` |
| PUT | `{ticket.upload_url}`（对象存储） | 文件二进制 | `{ file_id }` 或空（前端回退 `ticket.file_id`） |

## 9. Mock 行为（前端联调基线）

`VITE_DATA_SOURCE=mock` 时全站使用 `src/services/mock`：

- 演示盒：`box-perovskite`「钙钛矿太阳能电池稳定性」
- 论文 3 篇：`paper-additive`、`paper-moisture`（completed），`paper-hts`（failed，扫描件）
- 数据集 2 份：`ds-comparable`（60% RH / 25 °C，可比）、`ds-mismatch`（85 °C / 20% RH，不可比）
- 问答历史带 2 条 Evidence；可比/不可比分析结果各一
- 每次调用延迟 200–1200 ms（`VITE_MOCK_FAILURE_RATE` 可设 0–1 的随机失败率）
- 上传进度：`putToStorage` 分 20 步推进，约 1–3 秒完成
- 单段翻译：优先返回已有 `TranslationSegment`；没有预置译文的段落返回带「（Mock 机器翻译）」前缀的占位译文
- 原始 PDF：`paper-additive` / `paper-moisture` 提供 `public/mock-pdfs/*.pdf` 演示文件；其余论文 `url=null`
- 解析推进：粘贴正文导入 2.2 s 后 `completed`；新数据集 1.6 s 后 `completed`；问答 0.7 s→processing、1.9 s→completed/partial
- 确定性分支：无关问题 → `INSUFFICIENT_EVIDENCE`；不可比数据生成分析 → `INCOMPATIBLE_DATA`

自检页：`/services-check`（隐藏路由，自动跑 20 项检查）。

Mock 数据存在内存中，刷新即回到种子状态；运行时可用 `resetMockDb()` / `configureMock()`（均从 `src/services` 导出）。

## 10. 契约变更流程

1. 先改 `src/contracts`（字段、枚举、返回信封），不直接改页面；
2. 同步更新本文档的方法表与错误码；
3. 通知前端（A）与后端（B）双方，确认 Mock 与 HTTP 两种实现都能通过 `npm run typecheck`；
4. 不破坏已发布的枚举值；新增枚举值需要前后端同步兼容。
