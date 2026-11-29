# 成员 A · 接口接入指南（LabBox v0.1）

> 生成日期：2026-11-24  
> 适用范围：本工作区已实现的全部后端能力（任务 3.2 / 3.3 / 3.5 / 3.6 / 3.7 / 4.1 / 4.2 / 4.3 / 4.5 / 5.x）。  
> 契约基线：[数据结构与接口字段约定.md](数据结构与接口字段约定.md)。接口字段一律 `snake_case`，状态一律见该文档第 1 节。

---

## 1. 交付内容与能力对照

| 能力 | 任务 | 接口入口 | 状态 |
| --- | --- | --- | --- |
| PDF / 纯文本解析、证据片段 | 3.2 | `POST /boxes/{box_id}/papers/file`、`/papers/text` | 已实现 |
| 元信息提取与逐字段核对 | 3.3 | `GET/POST/PATCH /boxes/{box_id}/papers/{paper_id}/metadata` | 已实现 |
| 分段翻译（占位模型客户端） | 3.5 | `GET /papers/{paper_id}/translations`、`POST /papers/{paper_id}/translate`、`POST /papers/{paper_id}/translate-segment` | 已实现，模型为可替换占位实现 |
| 实验信息抽取 | 3.6 | `GET /papers/{paper_id}/experiment`、`GET /boxes/{box_id}/papers/{paper_id}/experiments` | 已实现 |
| 引用定位、实验卡片、阅读视图 | 3.7 | `GET /boxes/{box_id}/experiments/{experiment_id}/card`、`/evidence?field=`、`GET /boxes/{box_id}/papers/{paper_id}/reader` | 已实现 |
| 盒子资料隔离、索引状态、归属审计 | 4.1 | `GET /boxes/{box_id}/index`、`GET /boxes/{box_id}/audit`、笔记 CRUD | 已实现 |
| 盒内资料检索 | 4.2 | `POST /boxes/{box_id}/retrieval`、`GET /boxes/{box_id}/search` | 已实现（关键词召回，非向量检索） |
| 带依据问答 | 4.3 | `POST /boxes/{box_id}/qa`、`GET /boxes/{box_id}/qa/messages` | 已实现，答案客户端为可替换占位实现 |
| 任务模式与路由 | 4.5 | `POST /boxes/{box_id}/tasks` | 已实现 |
| CSV 数据导入与字段识别 | 5.2 | `POST /boxes/{box_id}/datasets` | 已实现 |
| 条件与单位核对 | 5.4 | `POST /datasets/{dataset_id}/compatibility`、`POST /boxes/{box_id}/analyses` | 已实现 |
| 拟合前检查与确认 | 5.5 | `POST /boxes/{box_id}/analyses`（curve_fit）、`POST /boxes/{box_id}/analyses/{analysis_id}/fit/confirm` | 已实现 |
| 基础图表与来源 | 5.6 | `GET /analyses/{analysis_id}` | 已实现 |
| 不可比时分开分析 | 5.7 | `POST /boxes/{box_id}/analyses`（separate_analysis） | 已实现 |

完整机器可读契约：

- `docs/openapi.json`：OpenAPI 3.1，可直接导入 Postman / Apifox / openapi-generator。
- `docs/postman_collection.json`：带变量 `base_url`、`box_id`、`paper_id`、`dataset_id` 的联调集合。
- `docs/API-接口速查表.md`：全部操作的速查表。

---

## 2. 启动后端

```bash
# 在仓库根目录
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[api]"

labbox-api
# 等价于：python -m labbox.api.app
```

默认地址 `http://127.0.0.1:8787`，交互式文档：

- Swagger UI：`http://127.0.0.1:8787/docs`
- OpenAPI JSON：`http://127.0.0.1:8787/openapi.json`

可用环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `LABBOX_API_HOST` | `127.0.0.1` | 监听地址 |
| `LABBOX_API_PORT` | `8787` | 端口 |
| `LABBOX_DATA_DIR` | `runtime/api` | 状态 JSON 与上传文件目录 |
| `LABBOX_CORS_ORIGINS` | 本地 5173 / 4173 | 逗号分隔的前端来源 |
| `LABBOX_TRANSLATION_TARGET` | `zh` | 默认翻译目标语言 |

> 当前状态存储在单个 JSON 文件里，适合本地联调与演示；不是多进程生产部署方案。

---

## 3. 统一约定（先看这一节）

### 3.1 Base URL 与请求头

| 项 | 约定 |
| --- | --- |
| Base URL | 开发环境 `http://127.0.0.1:8787`；前端只从一个配置项读取，不要散落硬编码 |
| 字段命名 | `snake_case` |
| JSON 请求 | `Content-Type: application/json` |
| 请求 ID | 建议每次请求带 `X-Request-Id: <uuid>`，响应会原样回传 |
| 时间 | ISO 8601 UTC，例如 `2026-11-24T09:00:00Z` |
| 空值 | 未知标量用 `null`，空列表用 `[]`，不要用空字符串冒充有效值 |

### 3.2 返回信封

除 `PUT /uploads/storage/{file_id}` 直传外，所有接口返回：

```json
{
  "request_id": "8f2c…",
  "server_time": "2026-11-24T09:00:00Z",
  "processing_status": "completed",
  "data": {},
  "warnings": [],
  "error": null
}
```

- `processing_status`：`queued | processing | completed | partial | failed`。
- `partial` 一定伴随非空 `warnings`，说明缺了什么。
- `failed` 时 `data = null`，`error` 为 `{ code, message, details, retryable }`。
- 业务分支（证据不足、数据不可比、需要补输入）按契约使用 HTTP 200 + `failed`，不要当网络错误处理。
- 任务接口（`POST /boxes/{box_id}/tasks`）在信封之上追加任务字段：`box_id`、`task_type`、`answer_type`、`needs_input[]`、`sub_tasks[]`、`citations[]`、`claims[]`、`unanswered[]`、`qa_id`。旧字段不受影响。

### 3.3 盒子隔离

- 所有盒内对象都必须带 `box_id`；`box_id` 只从 URL 路径取，服务端自行校验。
- 跨盒引用统一返回 `CROSS_BOX_REFERENCE` 或 `BOX_ACCESS_DENIED` 的措辞，不泄露对象在哪个盒子。
- 检索、问答、任务、分析都只在请求盒子内召回与计算。

### 3.4 状态与轮询

当前实现是同步处理：导入请求返回时 `processing_status` 已经是最终或 `partial`。前端仍建议保留轮询逻辑：

| 对象 | 轮询接口 | 建议间隔 |
| --- | --- | --- |
| 论文 | `GET /papers/{paper_id}` | 1.5–2 s |
| 数据集 | `GET /datasets/{dataset_id}` | 1.5–2 s |
| 问答 | `GET /boxes/{box_id}/qa/messages` | 1.5–2 s |

遇到 `processing/queued` 显示进度；`partial` 展示 `warnings`；`failed` 展示 `error.code` 对应的原因与下一步。

### 3.5 常见错误码

完整表见 [数据结构与接口字段约定.md 第 10 节](数据结构与接口字段约定.md#10-错误对象与接口响应)。

| code | 场景 | 前端下一步 |
| --- | --- | --- |
| `NOT_FOUND` | 盒子 / 论文 / 数据集 / 分析不存在 | 回列表刷新 |
| `PARSE_FAILED` | 论文没有正文或解析失败 | 引导粘贴正文或重新上传 |
| `FILE_TOO_LARGE` / `UNSUPPORTED_TYPE` | 上传限制 | 提示上限与支持类型 |
| `META_REVIEW_INVALID` | 元信息核对不合法（未知字段、状态错误、确认为空） | 修正表单 |
| `RETRIEVAL_*` | 检索参数错误或索引不可用 | 修正筛选 / 重建索引 |
| `TASK_*` / `FIT_*` | 任务缺少输入或拟合门控阻断 | 用 `needs_input[].field` 打开补充表单 |
| `INCOMPATIBLE_DATA` | 条件不可比，禁止合并拟合 | 展示原因，改为分开分析 |
| `INTERNAL` | 服务异常（网络/超时也归此类） | 展示重试 |

只对 `error.retryable === true` 显示“重试”按钮；`needs_input` 非空时显示补充表单，不要显示重试。

---

## 4. 推荐联调顺序（一条链路跑通全部能力）

1. `POST /boxes` 创建盒子，记下 `box_id`。
2. `POST /boxes/{box_id}/papers/text` 粘贴论文正文（或走上传后 `POST …/papers/file`），记下 `paper_id`。
3. `GET /boxes/{box_id}/papers/{paper_id}/metadata` 查看元信息报告；`PATCH` 逐字段确认。
4. `GET /boxes/{box_id}/papers/{paper_id}/experiments` 取实验记录；`GET …/experiments/{id}/card` 取卡片；`GET …/reader` 取阅读视图。
5. `POST /boxes/{box_id}/notes` 新建笔记；`POST /boxes/{box_id}/retrieval` 验证检索能同时召回论文片段、卡片字段与笔记。
6. `POST /boxes/{box_id}/qa` 或 `POST /boxes/{box_id}/tasks` 提问；结果会写入 `GET /boxes/{box_id}/qa/messages`。
7. 上传 CSV：`POST /uploads/tickets` → `PUT upload_url` → `POST /boxes/{box_id}/datasets`。
8. `POST /datasets/{dataset_id}/mappings` 建立列映射；`PATCH /mappings/{id}` 确认。
9. `POST /datasets/{dataset_id}/compatibility` 做条件与单位核对。
10. `POST /boxes/{box_id}/analyses` 做统计 / 拟合 / 分开分析；`POST /analyses/{id}/save-to-box` 保存到资料树。

---

## 5. 关键请求与响应示例

### 5.1 创建盒子

```http
POST /boxes
Content-Type: application/json

{"name": "钙钛矿稳定性", "description": "演示盒子"}
```

```json
{
  "request_id": "…",
  "processing_status": "completed",
  "data": {
    "id": "box-…",
    "schema_version": "1.0",
    "name": "钙钛矿稳定性",
    "description": "演示盒子",
    "created_at": "…",
    "updated_at": "…",
    "paper_ids": [],
    "dataset_ids": [],
    "analysis_ids": []
  },
  "warnings": [],
  "error": null
}
```

### 5.2 粘贴正文导入

```http
POST /boxes/{box_id}/papers/text
Content-Type: application/json

{"title": "生物炭吸附", "text": "标题\n\n摘要：…\n\n1. 材料与方法\n…"}
```

响应 `data` 是 `Paper`，并包含：

- `processing_status`：`completed | partial | failed`
- `pages: [{page_number, paragraphs[]}]`（阅读器分页）
- `error: {code, message} | null`
- `metadata_review` / `metadata_evidence_ids`（逐字段核对状态与出处）

### 5.3 元信息报告（`GET …/metadata`）

```json
{
  "schema_version": "1.0",
  "paper_id": "paper-…",
  "box_id": "box-…",
  "processing_status": "partial",
  "fields": [
    {
      "field": "title",
      "label": "标题",
      "value": "生物炭对亚甲基蓝的吸附动力学",
      "review_status": "pending",
      "evidence_ids": ["span-…"],
      "origin": "paper_text",
      "note": null
    }
  ],
  "extracted": ["title", "abstract"],
  "needs_review": ["authors"],
  "missing": ["doi"],
  "new_evidence_ids": [],
  "warnings": []
}
```

逐字段核对：

```http
PATCH /boxes/{box_id}/papers/{paper_id}/metadata
Content-Type: application/json

{
  "fields": {
    "title": {"review_status": "confirmed"},
    "authors": {"review_status": "confirmed", "value": ["Lin C", "Zhou M"]},
    "doi": {"review_status": "confirmed", "value": "10.1000/xyz"}
  }
}
```

`confirmed` 只能由这个接口写入；值为空时不能确认。

### 5.4 实验卡片（`GET …/experiments/{id}/card`）

```json
{
  "experiment_id": "exp-…",
  "box_id": "box-…",
  "paper_id": "paper-…",
  "paper_title": "…",
  "name": "RH600（pyrolysed）",
  "title": "RH600（pyrolysed）",
  "review_status": "pending",
  "review_label": "待核对",
  "sections": [
    {
      "key": "conditions",
      "title": "条件",
      "values": [
        {
          "field_key": "conditions[0]",
          "label": "温度",
          "value": "25 摄氏度",
          "value_display": "25 摄氏度",
          "unit": "摄氏度",
          "raw_value": "25 摄氏度",
          "review_status": "pending",
          "review_label": "待核对",
          "is_reported": true,
          "evidence": {
            "field_key": "conditions[0]",
            "status": "resolved",
            "refs": [
              {
                "evidence_id": "span-…",
                "paper_id": "paper-…",
                "text": "…温度 25 摄氏度…",
                "locator": {"label": "第 2 页 · 段落 3", "has_page": true},
                "url": "/…"
              }
            ],
            "unavailable": []
          }
        }
      ],
      "empty_label": null
    }
  ],
  "record_evidence": {"…": "…"},
  "warnings": []
}
```

- 未报告字段显示 `value = "未报告"`、`is_reported = false`，不要当 0。
- `evidence.status`：`resolved | no_evidence | unresolved`；`refs` 为空时不要给可点击链接。
- 字段级出处也可单独查：`GET /boxes/{box_id}/experiments/{experiment_id}/evidence?field=conditions[0]`。

### 5.5 检索（`POST /boxes/{box_id}/retrieval`）

```http
POST /boxes/{box_id}/retrieval
Content-Type: application/json

{"question": "25 摄氏度下去除率如何", "limit": 5, "min_relevance": 0.3}
```

响应 `data`：

```json
{
  "box_id": "box-…",
  "question": "…",
  "has_sufficient_evidence": true,
  "no_evidence_reason": null,
  "results": [
    {
      "box_id": "box-…",
      "source_type": "paper_span",
      "source_object_id": "span-…",
      "relevance": 0.62,
      "match_channel": "original",
      "matched_terms": ["摄氏度"],
      "snippet": "…",
      "evidence_ids": ["span-…"],
      "provenance": {
        "paper_id": "paper-…",
        "paper_title": "…",
        "page_start": 2,
        "paragraph_index": 3,
        "locator": "第 2 页 · 段落 3"
      }
    }
  ],
  "citations": [],
  "sources_searched": ["paper_span", "experiment_card", "note"],
  "sources_unavailable": [],
  "counts": {"…": 0},
  "relevance_policy": {"min_relevance": 0.3, "scale": "0-1 ranking score"}
}
```

`relevance` 是同一盒子内的 0–1 排序分，不是概率，也不是对论文结论可信度的判断。  
`GET /boxes/{box_id}/search?query=…&limit=…&source_types=paper,note` 是同一检索的轻量视图，`source_types` 支持 `paper`、`experiment_card`、`note`。

### 5.6 任务模式（`POST /boxes/{box_id}/tasks`）

```http
POST /boxes/{box_id}/tasks
Content-Type: application/json

{
  "task_type": "paper_comparison",
  "question": "对比两篇论文的吸附条件",
  "paper_ids": ["paper-a", "paper-b"]
}
```

`task_type` 可省略（路由推断），可选值：

`paper_summary | experiment_extraction | paper_comparison | data_analysis | box_qa`

响应（任务信封）：

```json
{
  "request_id": "…",
  "box_id": "box-…",
  "task_type": "paper_comparison",
  "answer_type": "paper_comparison",
  "processing_status": "completed",
  "data": {"comparison_dimensions": [], "conclusion_allowed": false},
  "answer": "…",
  "warnings": [],
  "error": null,
  "needs_input": [],
  "citations": [],
  "claims": [],
  "unanswered": [],
  "route": {"task_type": "paper_comparison", "rule": "…"},
  "sub_tasks": [],
  "qa_id": "qa-…",
  "created_at": "…",
  "completed_at": "…"
}
```

- 缺少关键输入时返回 `processing_status = "failed"`、`error.code = "TASK_INPUT_REQUIRED"`、`needs_input[]` 非空。  
  按 `needs_input[].field` 打开补充表单，`options[]` 是本盒可直接选择的候选。
- 混合请求返回 `task_type = "task_plan"`，`sub_tasks[]` 各自带状态、结果、引用与错误。
- 一次请求只落一条 `QARecord`（父计划记录除外），可用 `qa_id` 在 `GET /boxes/{box_id}/qa/messages` 中找到。

### 5.7 CSV 上传

1. `POST /uploads/tickets`：

```json
{"file_name": "data.csv", "size": 1234, "mime": "text/csv"}
```

```json
{
  "upload_url": "http://127.0.0.1:8787/uploads/storage/{file_id}?token=…",
  "file_id": "…",
  "expires_at": "…",
  "max_bytes": 20971520,
  "allowed_mime": ["text/csv", "application/pdf"]
}
```

2. `PUT {upload_url}`，请求体为文件二进制，**不要**带 `Authorization` 或 `X-Request-Id`。
3. `POST /boxes/{box_id}/datasets`：

```json
{"file_id": "…", "file_name": "data.csv", "name": "吸附实验数据"}
```

`data` 为 `Dataset`，关键字段：

- `columns[]`：`{name, display_name, data_type, unit, role, missing_count, review_status}`
- `preview_rows[]`、`row_count`、`column_count`、`encoding`、`delimiter`
- `summary`（结构化摘要对象）与 `summary_text`（一段可读摘要）
- `warnings[]`：编码、错位行、单位线索等需要人工核对的原因

### 5.8 条件与单位核对

```http
POST /datasets/{dataset_id}/compatibility
Content-Type: application/json

{"box_id": "box-…", "paper_ids": ["paper-…"]}
```

响应 `data`：

```json
{
  "id": "compat-…",
  "comparability_status": "comparable | needs_confirmation | not_comparable",
  "items": [
    {
      "dimension": "meaning | unit | condition | method | sample",
      "user_value": "25 摄氏度",
      "paper_value": "25 °C",
      "verdict": "match | convert | unknown",
      "reason": "…"
    }
  ],
  "summary": "…"
}
```

在分析请求里带上 `compatibility_id`；当结论不是 `comparable` 时，拟合类请求会返回 `INCOMPATIBLE_DATA`，不要把结果强行合并。

### 5.9 分析结果

`POST /boxes/{box_id}/analyses` 常用字段：

```json
{
  "analysis_type": "data_summary | comparability_check | curve_fit | separate_analysis | group_comparison",
  "dataset_id": "…",
  "paper_ids": ["…"],
  "variable_mappings": [],
  "fit_options": {},
  "compatibility_id": "…"
}
```

响应 `data` 为 `AnalysisResult`，重点字段：

- `analysis_type`、`method`、`summary`、`metrics[]`、`charts[]`
- `fit_state`、`fit_preflight`、`fit_confirmation`、`fit_fingerprint`（拟合门控）
- `analysis_groups[]`、`separation_reasons[]`、`required_information[]`（分开分析）
- `comparability_status`、`comparability_checks[]`
- `variable_mappings[]`、`evidence_ids[]`、`limitations[]`、`warnings[]`

拟合确认：

```http
POST /boxes/{box_id}/analyses/{analysis_id}/fit/confirm
Content-Type: application/json

{
  "preflight_id": "…",
  "fingerprint": "…",
  "confirmed": true,
  "confirmed_items": ["…"],
  "mappings": [],
  "conversions": [],
  "group_by": null,
  "fit_range": null
}
```

只有指纹一致且确认完整才会执行拟合；否则返回 `FIT_CONFIRMATION_*`，不会“裸确认”通过。

---

## 6. 前端接入建议

1. **单一服务层**：组件不要直接 `fetch`，统一封装 `services/`；Base URL 来自一个环境变量（如 `VITE_API_BASE_URL`）。
2. **类型来源**：优先用 `docs/openapi.json` 生成 TypeScript 类型，或按本指南与契约手写 `contracts/`。
3. **错误分支**：只按 `error.code` 与 `processing_status` 分支；`message` 是给人看的，不要做字符串匹配。
4. **补充表单**：`needs_input[]` 非空时显示表单，`options[]` 直接作为下拉候选；不要提示“重试”。
5. **引用跳转**：`evidence_ids` → `GET /evidence/{id}` 或卡片的 `evidence.refs[].locator/url`；没有页码时只显示“段落 N”，不要编页码。
6. **盒内隔离**：切换盒子时取消旧请求（`AbortSignal`），查询缓存按 `box_id` 分区。
7. **上传**：先取票再直传，成功后只把 `file_id` 交给建论文/建数据集接口；注意票 15 分钟过期。
8. **占位能力**：问答与翻译当前是明确标注的开发占位实现，回答/译文可能不完整；UI 应展示 `warnings`，不要把占位结果当生产模型输出。

---

## 7. 已知限制（联调时先对齐）

| 项 | 现状 | 对前端的影响 |
| --- | --- | --- |
| 鉴权 | 本地演示身份 `local-dev`，`GET /me` 返回 `authenticated=false` | 不要做登录态强校验 |
| 题录解析 | 未接入 Crossref / 出版社服务，`POST /papers/resolve-link` 返回 `NOT_FOUND` | 请用户手填题名、作者、年份后走 `papers/link` |
| OCR | 不支持扫描件；无文本层返回 `PARSE_PDF_NO_TEXT_LAYER` | 引导上传可搜索 PDF 或粘贴正文 |
| 翻译 / 问答模型 | 配置 `LABBOX_LLM_API_KEY` 后为真实 `deepseek-flash`；未配置时回退到 `DevPlaceholderClient` / `DevExtractiveClient` | 结果带 `client_kind`；占位结果带 `warnings`，不可当生产输出 |
| 检索 | 关键词 + 规则打分，非向量 / LLM | 无关问题返回空结果而非弱相关片段 |
| 持久化 | 单进程 JSON 状态文件 | 不适合多实例并发；清空 `LABBOX_DATA_DIR` 可重置 |
| 异步任务 | 当前同步返回最终状态 | 轮询逻辑可保留，但通常一次即完成 |

---

## 8. 入口文件与模块位置

| 文件 | 内容 |
| --- | --- |
| `labbox/api/app.py` | FastAPI 应用、路由、统一信封、运行时状态 |
| `labbox/api/__init__.py` | 包入口 |
| `tests/test_api_integration.py` | 接口回归测试（可直接当调用示例） |
| `docs/openapi.json` | OpenAPI 契约 |
| `docs/postman_collection.json` | Postman 联调集合 |
| `docs/API-接口速查表.md` | 全部操作速查 |

有问题时先跑：

```bash
pytest tests/test_api_integration.py -q
```

测试里的请求体就是成员 A 可以直接复制的调用示例。
