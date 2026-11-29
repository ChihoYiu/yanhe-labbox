# 研盒 LabBox 数据结构与接口字段约定

> 来源：团队 v0.1 初稿（2026-11 交接文件），归档于前端仓库 `docs/DATA-CONTRACT.md`。
>
> **前端落地说明（2026-11-20）**：`src/contracts` 已按本文档切换为 `snake_case`，状态统一为 `processing_status` / `review_status`。以下前端扩展字段已在代码中保留，待后端确认：
> - `Paper.pages[]`：阅读器所需的页/段落结构（文档未定义解析正文接口）。
> - `Paper.error`：解析失败原因，供「正文未完整解析」细条展示。
> - `ProjectBox.paper_ids / dataset_ids / analysis_ids`：首页统计与盒内校验。
> - `Dataset.summary`：数据集页面的一段可读摘要。
> - `AnalysisResult.metrics` 使用 `{name,label,value,unit}[]`，`charts` 使用扩展后的 `ChartSpec`（含 `x_label/y_label/series`）。
> - `QARecord.error` 统一为共享 `ErrorInfo`，且仅在 `processing_status='failed'` 时非空；`QARecord.warnings?: string[]` 为前向兼容的可选字段，用于 `partial` 缺失范围说明。
> - 定位口径：当 `EvidenceSpan.page_start` 存在时，`paragraph_index` 表示**该页内**段落序号（0 开始），与阅读器 `data-paragraph-id="${page_start}-${paragraph_index}"` 一致；跨页片段以 `page_start` 作为落点，`page_end` 仅用于标注范围。


> 版本：v0.1（团队初稿）  
> 目的：统一前端、Agent 和数据处理模块使用的对象字段，减少联调时字段含义不一致。本文中的 `required` 表示创建对象或返回结果时必须提供；尚未确定的值使用 `null`，不要用空字符串冒充有效数据。

## 1. 协作约定

| 约定项 | 统一规则 |
| --- | --- |
| 接口格式 | JSON；文件内容通过上传接口传输，JSON 中只保存文件元信息和内部引用。 |
| 字段命名 | `snake_case`，例如 `box_id`、`created_at`。 |
| ID | 字符串 UUID；创建对象时由后端生成。前端可用临时 ID 做上传进度展示，但保存成功后应替换为后端 ID。 |
| 时间 | ISO 8601 UTC，例如 `2026-11-20T08:30:00Z`。 |
| 缺失值 | 未知或未解析到的标量使用 `null`；数组没有条目时返回 `[]`。不得猜测、补造实验参数。 |
| 单位 | 原始单位保存在 `unit`；只有经过确认的换算值才写入 `normalized_value` 和 `normalized_unit`。 |
| 溯源 | Agent 提取或回答中的论文事实必须关联 `evidence_id`；界面应能从引用回到论文位置。 |
| 多盒子隔离 | 所有盒子内对象都必须有 `box_id`。检索、问答和分析仅处理请求指定盒子中的资料。 |
| 版本 | 有持久化的核心对象加 `schema_version`，当前统一使用 `"1.0"`。字段新增尽量向后兼容；改名或改变含义需先同步前后端。 |

### 通用状态值

```text
processing_status: queued | processing | completed | partial | failed
review_status: pending | confirmed | needs_review
```

- `partial` 表示部分内容成功，必须同时返回 `warnings`，说明缺失范围。
- `failed` 表示本次处理未得到可用结果；可以返回 `error`，但不得把失败包装成空的成功结果。
- 用户确认过的变量映射或抽取字段使用 `review_status: confirmed`；系统自动提取且未核对的内容默认为 `pending` 或 `needs_review`。

## 2. 对象关系

```mermaid
erDiagram
    BOX ||--o{ PAPER : contains
    BOX ||--o{ DATASET : contains
    BOX ||--o{ QA_RECORD : contains
    BOX ||--o{ ANALYSIS_RESULT : contains
    PAPER ||--o{ EVIDENCE_SPAN : has
    PAPER ||--o{ EXPERIMENT_INFO : describes
    QA_RECORD }o--o{ EVIDENCE_SPAN : cites
    ANALYSIS_RESULT }o--o{ DATASET : uses
    ANALYSIS_RESULT }o--o{ PAPER : compares
    ANALYSIS_RESULT }o--o{ EXPERIMENT_INFO : references
```

## 3. 课题盒子 `ProjectBox`

一个盒子代表一个课题或实验方向，是论文、数据、问答和分析记录的共同归属范围。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 盒子 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `name` | `string` | 是 | 盒子名称，例如“生物炭吸附亚甲基蓝”。 |
| `description` | `string \| null` | 否 | 研究问题、目标或备注。 |
| `created_at` | `datetime` | 是 | 创建时间。 |
| `updated_at` | `datetime` | 是 | 最近更新时间。 |

**示例**

```json
{
  "id": "box-uuid",
  "schema_version": "1.0",
  "name": "生物炭吸附亚甲基蓝",
  "description": "比较不同 pH 和吸附时间下的吸附效果",
  "created_at": "2026-11-20T08:30:00Z",
  "updated_at": "2026-11-20T08:30:00Z"
}
```

## 4. 论文 `Paper`

论文对象保存文献元信息、导入来源和解析状态。PDF 原文件不放在 JSON 字段中。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 论文 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `box_id` | `string` | 是 | 所属盒子。 |
| `title` | `string \| null` | 否 | 论文标题；解析不到时为 `null`。 |
| `authors` | `string[]` | 是 | 作者列表；未知时为 `[]`。 |
| `year` | `integer \| null` | 否 | 出版年份。 |
| `abstract` | `string \| null` | 否 | 摘要原文。 |
| `language` | `string \| null` | 否 | 语言代码，如 `zh`、`en`。 |
| `source_type` | `enum` | 是 | `pdf_upload`、`pasted_text`、`doi`、`url`。 |
| `source_url` | `string \| null` | 否 | 论文或出版页面链接。 |
| `doi` | `string \| null` | 否 | DOI；有则保存规范化值。 |
| `file_name` | `string \| null` | 否 | 上传文件名。 |
| `file_size_bytes` | `integer \| null` | 否 | 原文件大小。 |
| `file_ref` | `string \| null` | 否 | 后端内部文件引用；不要当作公开下载 URL。 |
| `processing_status` | `enum` | 是 | 解析状态，取通用状态值。 |
| `warnings` | `string[]` | 是 | 解析提示；没有提示时为 `[]`。 |
| `created_at` | `datetime` | 是 | 导入时间。 |
| `updated_at` | `datetime` | 是 | 最近更新时间。 |

**导入说明：**链接或 DOI 在首版只保证保存元信息和来源，不承诺自动获取全文。PDF 无文本层或解析不完整时应使用 `partial` 或 `failed` 并返回 `warnings`。

## 5. 证据片段 `EvidenceSpan`

证据片段是论文中的原文位置，也是 Agent 引用的基础。每个被抽取的实验参数、论文结论和问答引用都应能指向一个或多个片段。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 证据片段 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `box_id` | `string` | 是 | 所属盒子，便于检索隔离。 |
| `paper_id` | `string` | 是 | 来源论文。 |
| `section` | `string \| null` | 否 | 章节名，如 `Methods`、`Results`。 |
| `page_start` | `integer \| null` | 否 | 起始页，从 1 开始。 |
| `page_end` | `integer \| null` | 否 | 结束页；单页片段可与 `page_start` 相同。 |
| `paragraph_index` | `integer \| null` | 否 | 解析文本中的段落序号，从 0 开始。 |
| `text` | `string` | 是 | 论文原文片段，不应由 Agent 改写。 |
| `translated_text` | `string \| null` | 否 | 对应译文；未翻译时为 `null`。 |
| `language` | `string \| null` | 否 | 原文语言代码。 |
| `created_at` | `datetime` | 是 | 建立索引的时间。 |

定位策略：至少保存 `paper_id` 和 `text`；可获得页码时保存 `page_start`。若 PDF 无稳定页码，则用 `section`、`paragraph_index` 和原文片段定位。

## 6. 实验信息 `ExperimentInfo`

实验信息保存从论文或用户笔记中整理出的结构化方法、条件和结果。一个论文可以对应多条实验记录，例如不同处理组或不同实验阶段。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 实验信息 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `box_id` | `string` | 是 | 所属盒子。 |
| `paper_id` | `string \| null` | 否 | 来源论文；用户手工新建时可为 `null`。 |
| `name` | `string \| null` | 否 | 实验或处理组名称。 |
| `research_object` | `string \| null` | 否 | 研究对象或样本。 |
| `materials` | `StructuredValue[]` | 是 | 材料、试剂、设备等；无记录时为 `[]`。 |
| `methods` | `StructuredValue[]` | 是 | 方法或操作步骤；无记录时为 `[]`。 |
| `variables` | `Variable[]` | 是 | 变量清单；无记录时为 `[]`。 |
| `conditions` | `StructuredValue[]` | 是 | 温度、pH、时间、浓度等条件。 |
| `results` | `StructuredValue[]` | 是 | 结果指标或结论摘要。 |
| `limitations` | `string[]` | 是 | 论文明确提到或用户记录的限制；未知时为 `[]`。 |
| `evidence_ids` | `string[]` | 是 | 支持该记录的证据片段 UUID。 |
| `review_status` | `enum` | 是 | `pending`、`confirmed`、`needs_review`。 |
| `created_at` | `datetime` | 是 | 创建时间。 |
| `updated_at` | `datetime` | 是 | 最近更新时间。 |

### 6.1 可复用的嵌套结构

```json
{
  "name": "temperature",
  "raw_value": "25 °C",
  "normalized_value": 25,
  "normalized_unit": "°C",
  "unit": "°C",
  "evidence_ids": ["evidence-uuid"],
  "review_status": "pending"
}
```

`StructuredValue` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | `string` | 标准化字段名，如 `temperature`、`adsorbent_dose`。 |
| `raw_value` | `string \| null` | 原文中的值或表达。 |
| `normalized_value` | `number \| string \| null` | 标准化值；不能安全标准化时为 `null`。 |
| `normalized_unit` | `string \| null` | 标准化单位；未经换算时可以与 `unit` 相同。 |
| `unit` | `string \| null` | 原文单位。 |
| `evidence_ids` | `string[]` | 依据片段。 |
| `review_status` | `enum` | 核对状态。 |

`Variable` 在 `StructuredValue` 基础上增加：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `role` | `enum` | `independent`、`dependent`、`control`、`other`。 |
| `data_type` | `enum \| null` | `number`、`category`、`datetime`、`text`。 |

## 7. 数据集 `Dataset`

首版仅承诺 CSV。上传成功后保存字段描述、预览和内部文件引用；完整数据仍由后端文件存储或数据服务管理。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 数据集 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `box_id` | `string` | 是 | 所属盒子。 |
| `name` | `string` | 是 | 用户可读名称。 |
| `file_name` | `string` | 是 | 上传文件名。 |
| `file_size_bytes` | `integer` | 是 | 文件大小。 |
| `format` | `enum` | 是 | 首版固定为 `csv`。 |
| `encoding` | `string \| null` | 否 | 识别到的编码，如 `utf-8`、`utf-8-sig`。 |
| `delimiter` | `string \| null` | 否 | 分隔符，首版默认逗号。 |
| `row_count` | `integer \| null` | 否 | 数据行数，不含表头。 |
| `column_count` | `integer \| null` | 否 | 列数。 |
| `columns` | `DatasetColumn[]` | 是 | 字段描述。 |
| `preview_rows` | `object[]` | 是 | 最多前 20 行预览；不作为完整数据存储。 |
| `data_ref` | `string \| null` | 否 | 后端内部数据引用。 |
| `processing_status` | `enum` | 是 | 读取和校验状态。 |
| `warnings` | `string[]` | 是 | 缺失值、混合类型等提示。 |
| `created_at` | `datetime` | 是 | 上传时间。 |
| `updated_at` | `datetime` | 是 | 最近更新时间。 |

`DatasetColumn` 字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `name` | `string` | 是 | CSV 原始列名。 |
| `display_name` | `string` | 是 | 页面显示名；初始可与 `name` 相同。 |
| `data_type` | `enum` | 是 | `number`、`category`、`datetime`、`text`、`mixed`。 |
| `unit` | `string \| null` | 否 | 已识别或用户确认的单位。 |
| `role` | `enum` | 是 | `independent`、`dependent`、`condition`、`identifier`、`other`、`unknown`。 |
| `missing_count` | `integer` | 是 | 缺失值数量。 |
| `review_status` | `enum` | 是 | 字段识别核对状态。 |

**CSV 初始限制建议：**不超过 10 MB、100,000 行、100 列；只接受一行表头和逗号分隔。超限拒绝导入并提示原因，不静默截断。扫描件 PDF、Excel 工作簿和自动 OCR 暂不纳入首版字段契约。

## 8. 问答记录 `QARecord`

一次用户提问和 Agent 回答组成一条记录。若后续需要多轮会话，再增加 `Conversation` 对象；首版不把会话和单条问答混为一体。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 问答 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `box_id` | `string` | 是 | 当前问答所用盒子。 |
| `question` | `string` | 是 | 用户原始问题。 |
| `answer` | `string \| null` | 否 | 回答正文；处理中或失败时可以为 `null`。 |
| `answer_type` | `enum` | 是 | `box_qa`、`translation`、`paper_summary`、`experiment_extraction`、`paper_comparison`、`data_question`。 |
| `citations` | `Citation[]` | 是 | 引用列表；无依据时为 `[]`，同时应在回答中说明。 |
| `processing_status` | `enum` | 是 | 处理状态。 |
| `error` | `ErrorInfo \| null` | 否 | 失败信息；非失败时为 `null`。 |
| `created_at` | `datetime` | 是 | 提问时间。 |
| `completed_at` | `datetime \| null` | 否 | 完成时间。 |

`Citation` 字段：`evidence_id: string`、`paper_id: string`、`quote: string`、`page_start: integer | null`、`relevance: number | null`。`quote` 应来自证据片段原文，避免只显示论文标题而无法核对依据。

## 9. 分析结果 `AnalysisResult`

分析结果记录输入数据、比较判断、变量映射和结果摘要。图表数据可用独立文件或对象存储，字段中保存可读配置和内部引用。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 是 | 分析结果 UUID。 |
| `schema_version` | `string` | 是 | 当前为 `"1.0"`。 |
| `box_id` | `string` | 是 | 所属盒子。 |
| `title` | `string` | 是 | 分析名称。 |
| `analysis_type` | `enum` | 是 | `data_summary`、`comparability_check`、`curve_fit`、`separate_analysis`、`paper_comparison`。 |
| `dataset_ids` | `string[]` | 是 | 使用的数据集 UUID；没有则为 `[]`。 |
| `paper_ids` | `string[]` | 是 | 参与比较的论文 UUID；没有则为 `[]`。 |
| `experiment_info_ids` | `string[]` | 是 | 相关实验信息 UUID。 |
| `variable_mappings` | `VariableMapping[]` | 是 | 用户数据列与标准变量、论文变量之间的对应关系。 |
| `comparability_status` | `enum \| null` | 否 | `comparable`、`needs_confirmation`、`not_comparable`；非比较任务可为 `null`。 |
| `method` | `string \| null` | 否 | 统计、拟合或比较方法。 |
| `summary` | `string \| null` | 否 | 主要结论或结果摘要。 |
| `metrics` | `object[]` | 是 | 指标和数值，如拟合参数、样本量；无则为 `[]`。 |
| `charts` | `ChartSpec[]` | 是 | 图表配置和数据引用；无则为 `[]`。 |
| `limitations` | `string[]` | 是 | 数据范围、假设及解释限制。 |
| `evidence_ids` | `string[]` | 是 | 论文依据片段。 |
| `processing_status` | `enum` | 是 | 处理状态。 |
| `created_at` | `datetime` | 是 | 创建时间。 |

`metrics` 在 `analysis_type="comparability_check"` 时按可比性维度扩展：
`{ key, dimension, user_value, paper_value, verdict, reason, evidence_ids? }`，其中
`dimension ∈ meaning | unit | condition | method | sample`，
`verdict ∈ match | convert | unknown`。普通拟合指标仍使用 `{name,label,value,unit}`。

`VariableMapping` 最少包含：`dataset_id`、`column_name`、`standard_name`、`dataset_unit`、`paper_variable_name`、`paper_unit`、`review_status`。未由用户确认的映射不能作为已确认事实。

`ChartSpec` 最少包含：`chart_type`、`title`、`x_axis`、`y_axis`、`series`、`unit`、`data_ref`。`series` 需说明每条曲线对应的数据集或论文，图表不得省略单位和来源。

**分析安全规则：**`not_comparable` 时不返回跨数据拟合参数；可以返回分组图、各自摘要和不能比较的原因。只有检查通过或用户确认后，才可以创建 `curve_fit` 结果。

## 10. 错误对象与接口响应

### 错误对象 `ErrorInfo`

```json
{
  "code": "CSV_ENCODING_UNSUPPORTED",
  "message": "无法识别文件编码，请另存为 UTF-8 CSV 后重试。",
  "details": {
    "file_name": "experiment.csv"
  },
  "retryable": true
}
```

`code` 用于前端区分错误，`message` 面向用户，`details` 可选，`retryable` 标识是否建议重试。错误信息中不要暴露服务器绝对路径或内部密钥。

### 异步任务统一响应

```json
{
  "request_id": "request-uuid",
  "processing_status": "processing",
  "data": null,
  "warnings": [],
  "error": null
}
```

完成时将 `data` 替换为对应对象；部分成功使用 `partial` 并列出 `warnings`；失败时使用 `failed` 并返回 `error`。前端根据 `processing_status` 决定显示进度、结果、警告或重试入口。

## 11. 建议的接口边界

具体 URL 可按选定框架调整，前后端需保持动作语义和请求字段一致。

| 动作 | 建议接口 | 请求重点 | 返回对象 |
| --- | --- | --- | --- |
| 创建盒子 | `POST /api/boxes` | `name`、`description` | `ProjectBox` |
| 导入论文 | `POST /api/boxes/{box_id}/papers` | 文件或文本、`source_type`、`source_url`/`doi` | `Paper` 和处理状态 |
| 查看论文 | `GET /api/boxes/{box_id}/papers/{paper_id}` | 路径 ID | `Paper`、`EvidenceSpan[]`、`ExperimentInfo[]` |
| 提问 | `POST /api/boxes/{box_id}/questions` | `question`、`answer_type` | `QARecord` 或异步任务状态 |
| 上传数据集 | `POST /api/boxes/{box_id}/datasets` | CSV 文件、`name` | `Dataset` 和字段识别状态 |
| 发起分析 | `POST /api/boxes/{box_id}/analyses` | 数据集 ID、变量映射、分析类型 | `AnalysisResult` 或异步任务状态 |
| 查看分析 | `GET /api/boxes/{box_id}/analyses/{analysis_id}` | 路径 ID | `AnalysisResult` |

## 12. 团队推进清单

状态标记：`[ ] 未开始`、`[~] 进行中`、`[R] 待联调/验收`、`[x] 完成`、`[!] 阻塞`。每次更新时填写负责人、日期和阻塞原因。

| 状态 | 工作项 | 主责建议 | 完成标准 / 联调产物 | 更新记录 |
| --- | --- | --- | --- | --- |
| [ ] | 确认通用 ID、时间、空值和状态枚举 | A + B | 双方确认第 1 节约定；前后端不再各自定义同名字段 |  |
| [ ] | 建立 `ProjectBox` 和盒子隔离字段 | A（页面）/ B（存储） | 创建盒子后，论文、数据和问答均带正确 `box_id` |  |
| [ ] | 建立 `Paper` 与导入状态 | B | 上传后能返回元信息、文件引用、解析状态和警告 |  |
| [ ] | 建立 `EvidenceSpan` 与引用跳转 | B（数据）/ A（界面） | Agent 引用可定位到论文页码或原文片段 |  |
| [ ] | 建立 `ExperimentInfo` 抽取结构 | B（抽取）/ A（卡片） | 条件、变量、结果带 `evidence_ids` 和核对状态 |  |
| [ ] | 定义 CSV 导入和 `DatasetColumn` | B（解析）/ A（上传预览） | 可识别列名、类型、单位线索、缺失值和预览行 |  |
| [ ] | 建立 `QARecord` 与 `Citation` | B（生成）/ A（展示） | 问题、回答、引用和处理状态字段一致 |  |
| [ ] | 建立 `AnalysisResult` 与变量映射 | B（分析）/ A（确认和展示） | 可比性结论、分析方法、图表来源和限制能保存、回看 |  |
| [ ] | 完成错误响应与异步状态联调 | A + B | 覆盖处理中、成功、部分成功、失败和可重试状态 |  |
| [ ] | 完成完整样例链路验收 | A + B | 从导入论文到问答、CSV 分析、保存结果，全程使用同一盒子 ID |  |

### 每次联调记录

| 日期 | 联调范围 | 发现的问题 / 字段差异 | 负责人 | 预计完成 | 状态 |
| --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |
|  |  |  |  |  |  |
|  |  |  |  |  |  |

## 13. 字段变更记录

任何字段增删、改名或含义变化先在此登记，并同步更新前后端。不要只在代码中单方面变更。

| 日期 | 对象/字段 | 变更内容 | 影响模块 | 提出人 | 确认人 |
| --- | --- | --- | --- | --- | --- |
| 2026-11-20 | `QARecord.error` | 改为共享 `ErrorInfo \| null`，仅在 `processing_status="failed"` 时非空 | Agent 问答 / P8·P9 | 前端 A | ShoweR |
| 2026-11-20 | `QARecord.warnings` | 新增可选 `warnings?: string[]`，承载 `partial` 缺失范围说明 | Agent 问答 / P8·P9 | 前端 A | ShoweR（待 B 确认字段持久化） |
| 2026-11-20 | `EvidenceSpan.paragraph_index` | 明确：`page_start` 存在时为该页内段落序号（0 开始）；跨页以 `page_start` 落点 | 阅读器引用跳转 | 前端 A | ShoweR |
| 2026-11-20 | `Dataset.error` | 新增可选 `error?: ErrorInfo \| null`，仅解析失败时非空 | 数据集页 / P11 | 前端 A | ShoweR |
| 2026-11-20 | `DatasetService.createDataset` | 入参增加可选 `name`（不改变 Dataset 字段名），用于用户命名数据集 | 数据集上传 / P11 | 前端 A | ShoweR |
| 2026-11-20 | `VariableMapping.conversion_*` | 新增可选字段：`conversion_factor`、`conversion_operator(add/multiply)`、`conversion_confirmed_by_user`、`conversion_marked_incomparable`，先按前向兼容落地 | 变量映射 / P12 | 前端 A | ShoweR |
| 2026-11-21 | `AnalysisResult.warnings` / `AnalysisResult.error` | 新增可选 `warnings?: string[]` 与 `error?: ErrorInfo \| null`；partial 展示缺失范围，failed 展示失败原因 | 分析页 / P13·P14 | 前端 A | ShoweR（待 B 确认持久化） |
| 2026-11-21 | `AnalysisMetric` 可比性扩展 | 新增可选 `key/dimension/user_value/paper_value/verdict/reason/evidence_ids`；仅 `comparability_check` 使用，前端经 `adaptComparabilityMetrics()` 归一化 | 分析 / P13 | 前端 A | ShoweR（待 B 确认 metrics 形状） |
