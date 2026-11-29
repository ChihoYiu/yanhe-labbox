# API 接口速查表（LabBox v0.1）

> 与 [成员A-接口接入指南.md](成员A-接口接入指南.md) 配套。除直传外，所有响应都包在
> `{ request_id, server_time, processing_status, data, warnings, error }` 信封中。
> Base URL 默认 `http://127.0.0.1:8787`；完整机器可读契约见 [openapi.json](openapi.json)。

## 0. 通用

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/health` | — | `{status, service}` |
| GET | `/me` | — | `{authenticated, user_id, display_name}` |
| POST | `/auth/logout` | — | `null` |

## 1. 盒子

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes` | — | `ProjectBox[]` |
| POST | `/boxes` | `{name, description}` | `ProjectBox` |
| GET | `/boxes/{box_id}` | — | `ProjectBox`（含 `paper_ids/dataset_ids/analysis_ids`） |

## 2. 论文导入与阅读

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/papers` | — | `Paper[]` |
| GET | `/papers/{paper_id}` | — | `Paper`（含 `pages/error`） |
| GET | `/boxes/{box_id}/papers/{paper_id}` | — | `Paper + spans[] + experiments[]` |
| POST | `/boxes/{box_id}/papers/file` | `{file_id, file_name}` | `Paper` |
| POST | `/boxes/{box_id}/papers/text` | `{title?, text, source_url?}` | `Paper` |
| POST | `/papers/resolve-link` | `{url}` | 当前未接题录服务，返回 `NOT_FOUND` |
| POST | `/boxes/{box_id}/papers/link` | `{url, title, authors, year}` | `Paper`（登记链接） |
| POST | `/papers/{paper_id}/reparse` | — | `Paper` |
| PATCH | `/papers/{paper_id}` | `{title}` | `Paper` |
| DELETE | `/papers/{paper_id}` | — | `null`（级联清理译文/证据/实验/映射） |
| GET | `/papers/{paper_id}/pdf` | — | `{url \| null, page_count \| null}` |
| GET | `/papers/{paper_id}/pdf/content` | — | PDF 二进制 |

## 3. 翻译

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/papers/{paper_id}/translations` | `?page={n}` 可选 | `TranslationSegment[]` |
| POST | `/papers/{paper_id}/translate` | — | `TranslationSegment[]` |
| POST | `/papers/{paper_id}/translate-segment` | `{page_number, paragraph_index}` | `TranslationSegment` |

> 配置 `LABBOX_LLM_API_KEY` 后使用真实翻译客户端（默认 `deepseek-flash`）；未配置时回退到 `DevPlaceholderClient`，结果会带 `warnings` 与 `client_kind=dev_placeholder`。

## 4. 元信息（任务 3.3）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/papers/{paper_id}/metadata` | — | `MetadataReport` |
| POST | `/boxes/{box_id}/papers/{paper_id}/metadata` | `{doi?, source_url?}` 可选 | `MetadataReport`（重新提取） |
| PATCH | `/boxes/{box_id}/papers/{paper_id}/metadata` | `{fields: {name: {review_status, value?, evidence_ids?}}}` | `MetadataReport`（更新后） |

`review_status`：`pending | needs_review | confirmed`；`confirmed` 只能由 PATCH 写入，且值不能为空。

## 5. 证据与实验卡片（任务 3.6 / 3.7）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/evidence` | — | `EvidenceSpan[]` |
| GET | `/evidence/{evidence_id}` | — | `EvidenceSpan` |
| GET | `/papers/{paper_id}/experiment` | — | `ExperimentInfo`（取第一条，缺则生成） |
| GET | `/boxes/{box_id}/experiments` | — | `ExperimentInfo[]` |
| GET | `/boxes/{box_id}/papers/{paper_id}/experiments` | — | `ExperimentInfo[]` |
| GET | `/boxes/{box_id}/experiments/{experiment_id}/card` | — | `ExperimentCard`（逐字段 `field_key` + `evidence`） |
| GET | `/boxes/{box_id}/experiments/{experiment_id}/evidence` | `?field=conditions[0]` | `FieldEvidence` |
| GET | `/boxes/{box_id}/papers/{paper_id}/reader` | — | `ReaderDocument`（分页/段落/证据面板） |

## 6. 笔记（任务 4.1）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/notes` | — | `Note[]` |
| POST | `/boxes/{box_id}/notes` | `{title?, content, source?}` | `Note`（201） |
| PATCH | `/notes/{note_id}` | `{title?, content?}` | `Note` |
| DELETE | `/notes/{note_id}` | — | `null` |

`source`：`manual | pasted | imported`。

## 7. 检索与索引（任务 4.1 / 4.2）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| POST | `/boxes/{box_id}/retrieval` | `{question, min_relevance?, limit?, per_source_limit?, sources?}` | 检索结果 + `results[]/citations[]/sources_unavailable[]/counts` |
| GET | `/boxes/{box_id}/search` | `?query=&limit=&source_types=paper,note` | `{query, results[], count, no_evidence_reason, ...}` |
| GET | `/boxes/{box_id}/index` | — | `{status, record_count, by_source_type, sources[], quarantined[]}` |
| GET | `/boxes/{box_id}/audit` | — | 每类资料的 `box_id` 对照表 |

检索 `sources` 取值：`paper_span | experiment_card | note`。  
`relevance` 是 0–1 排序分，不是概率；低于 `min_relevance` 的结果不会返回。

## 8. 问答（任务 4.3）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/qa/messages` | — | `QARecord[]`（升序） |
| DELETE | `/boxes/{box_id}/qa/messages` | `?confirm=true` | `{removed}` |
| POST | `/boxes/{box_id}/qa` | `{question, answer_type?}` | `QARecord`（含 `claims/citations/verification`） |

`answer_type`：`box_qa | translation | paper_summary | experiment_extraction | paper_comparison | data_question`。  
当前回答客户端：配置 `LABBOX_LLM_API_KEY` 时为真实模型（默认 `deepseek-flash`）；未配置时回退到 `DevExtractiveClient`，并在 `client_kind` 与 `warnings` 中明确标注。

## 9. 任务模式（任务 4.5）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| POST | `/boxes/{box_id}/tasks` | `{question, task_type?, paper_ids?, dataset_ids?, experiment_info_ids?, variable_mappings?, method?, data_context?, unit_conversions?, fit_options?, analysis_id?, fit_confirmation?}` | 任务信封：`task_type/answer_type/processing_status/data/answer/warnings/error/needs_input/sub_tasks/citations/claims/unanswered/qa_id` |

`task_type`：`paper_summary | experiment_extraction | paper_comparison | data_analysis | box_qa`；省略时自动路由；混合请求返回 `task_plan`。

## 10. 数据集与映射（任务 5.2）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| GET | `/boxes/{box_id}/datasets` | — | `Dataset[]` |
| POST | `/boxes/{box_id}/datasets` | `{file_id, file_name, name?}` | `Dataset`（201） |
| GET | `/datasets/{dataset_id}` | — | `Dataset` |
| PATCH | `/datasets/{dataset_id}` | `{file_name}` | `Dataset` |
| DELETE | `/datasets/{dataset_id}` | — | `null`（级联清理映射/可比性/依赖分析） |
| GET | `/datasets/{dataset_id}/mappings` | — | `VariableMapping[]` |
| POST | `/datasets/{dataset_id}/mappings` | `{column_name, standard_name, paper_variable_name, paper_id?, dataset_unit?, paper_unit?}` | `VariableMapping`（同列 upsert） |
| PATCH | `/mappings/{mapping_id}` | `{review_status \| status}` | `VariableMapping` |

`review_status`：`pending | confirmed | needs_review`（兼容 `suggested` / `rejected` 输入）。

## 11. 可比性与分析（任务 5.4 / 5.5 / 5.6 / 5.7）

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| POST | `/datasets/{dataset_id}/compatibility` | `{box_id, paper_ids}` | `CompatibilityResult` |
| POST | `/boxes/{box_id}/datasets/{dataset_id}/compatibility` | 同上 | `CompatibilityResult` |
| GET | `/compatibility/{compatibility_id}` | — | `CompatibilityResult` |
| GET | `/boxes/{box_id}/analyses` | — | `AnalysisResult[]`（仅已保存） |
| POST | `/boxes/{box_id}/analyses` | `{analysis_type, dataset_id, paper_ids, variable_mappings?, fit_options?, compatibility_id?}` | `AnalysisResult`（201） |
| GET | `/analyses/{analysis_id}` | — | `AnalysisResult` |
| GET | `/boxes/{box_id}/analyses/{analysis_id}` | — | `AnalysisResult` |
| POST | `/analyses/{analysis_id}/comparability-confirmation` | `{confirmed_dimensions[]}` | `AnalysisResult` |
| POST | `/boxes/{box_id}/analyses/{analysis_id}/fit/confirm` | `{preflight_id, fingerprint, confirmed, confirmed_items[], mappings[], conversions[], group_by?, fit_range?}` | 任务信封（`fit_state` 等） |
| POST | `/analyses/{analysis_id}/save-to-box` | — | `AnalysisResult`（幂等） |
| PATCH | `/analyses/{analysis_id}` | `{title}` | `AnalysisResult` |
| DELETE | `/analyses/{analysis_id}` | — | `null` |

`analysis_type`：`data_summary | comparability_check | curve_fit | separate_analysis | group_comparison`。  
不可比时拟合返回 `INCOMPATIBLE_DATA`，请改为 `separate_analysis`。

## 12. 上传

| METHOD | Path | 请求重点 | `data` |
| --- | --- | --- | --- |
| POST | `/uploads/tickets` | `{file_name, size, mime}` | `{upload_url, file_id, expires_at, max_bytes, allowed_mime}`（201） |
| PUT | `/uploads/storage/{file_id}?token=…` | 文件二进制 | `{file_id}`（**不走信封**） |

仅支持 `.pdf` / `.csv`，上限 20 MB，票据 15 分钟过期；直传成功后把 `file_id` 交给建论文或建数据集接口。

---

## 13. 字段枚举速查

| 枚举 | 取值 |
| --- | --- |
| `processing_status` | `queued / processing / completed / partial / failed` |
| `review_status` | `pending / confirmed / needs_review` |
| `source_type`（论文） | `pdf_upload / pasted_text / doi / url` |
| `source_type`（检索结果） | `paper_span / experiment_card / note` |
| `comparability_status` | `comparable / needs_confirmation / not_comparable` |
| `fit_state` | `blocked / awaiting_confirmation / confirmed / completed` |
| `claim.kind` | `paper_fact / synthesis / suggestion / box_record / computed_result` |
| `answer_type` | `box_qa / translation / paper_summary / experiment_extraction / paper_comparison / data_question / task_plan` |
