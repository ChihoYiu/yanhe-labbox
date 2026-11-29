# samples/ 说明

这里的文件全部由 `python tools/make_samples.py` 现场生成，是**合成夹具，不是论文**：
只用来触发解析器的各条代码路径（文本层、页码、章节标题、缺文本层、加密、损坏、格式错误）。

| 文件 | 用途 | 预期解析结果 |
| --- | --- | --- |
| `synthetic_paper.pdf` | 三页英文正文，含大字号标题、Abstract、编号章节、页眉页脚 | `completed`，片段带页码 1-3 |
| `synthetic_scanned.pdf` | 两页只有位图、无文本层 | `failed` + `PARSE_PDF_NO_TEXT_LAYER` |
| `synthetic_encrypted.pdf` | 口令加密 | `failed` + `PARSE_PDF_ENCRYPTED` |
| `synthetic_corrupt.pdf` | 有 `%PDF-` 头但结构损坏 | `failed` + `PARSE_PDF_CORRUPTED` |
| `synthetic_empty.pdf` | 0 字节 | `failed` + `PARSE_EMPTY_INPUT` |
| `synthetic_notes.docx` | zip 容器，非 PDF | `failed` + `PARSE_UNSUPPORTED_FORMAT` |
| `synthetic_pasted_text.txt` / `synthetic_pasted_zh.txt` | 粘贴文本入口样例 | `completed`，按 `paragraph_index` 定位 |
| `synthetic_experiment_paper.pdf` | 任务 3.6：两页英文正文，RH300／RH600 两个样品、区间值、近似值、上下限与明确局限 | 解析 `completed`；抽取 `partial`，样品分成多条记录 |
| `synthetic_experiment_zh.txt` | 任务 3.6：中文单样品完整报告，含明确局限 | 解析 `completed`；抽取 `completed`，一条记录七类信息齐全 |

真实论文的验收必须另外使用出版社 PDF；合成样例不能证明标题/摘要在真实排版下的识别率，也不能证明实验信息抽取在真实论文写法上的召回率。
