# 研盒 LabBox

研盒 LabBox 是面向高校科研入门的证据优先科研工作台：把论文、数据、实验条件、分析结论和笔记收进同一个“课题盒子”，让 Agent 的每次回答都能回到盒内论文、题录、数据或笔记。

- 公开演示：https://yanhe-labbox-cnx48vsfsdv.qoder.zone
- 源码仓库：https://github.com/ChihoYiu/yanhe-labbox
- 公开演示使用独立合成数据，可浏览、问答、新建、上传、编辑和删除；不包含作者真实论文
- 参赛帖：[docs/天池参赛帖-研盒LabBox.md](docs/天池参赛帖-研盒LabBox.md)
- 赛事：2026 Qoder 高校创造力大赛 · StudyHack 学习科研赛道

## 功能

- **论文导入**：PDF、粘贴正文、CAJ（PDF 封装 / KDH / 部分 CAJ / 带文本层 HN/C8）
- **论文阅读**：原文、译文、并排、PDF 视图；段落级引用回跳
- **题录问答**：作者、标题、年份、DOI、摘要、关键词、语言、来源链接从当前论文题录回答
- **证据优先问答**：先检索当前论文/盒子，再生成带引用的回答；题录、正文、笔记、实验卡片分开标注；网络检索只作明确标注的兜底
- **数据集**：CSV 导入、字段识别、变量映射、可比性检查、描述统计、箱线图与 SVG 导出
- **工作台**：资料树、论文卡片、分析记录、盒内笔记、文献关系白板
- **公开/私有隔离**：公开演示使用独立数据目录并开放完整体验；真实工作台可继续使用访问码保护

## 技术栈

- 前端：React 18、TypeScript、Vite、Tailwind CSS、TanStack Query、React Flow、Recharts
- 后端：FastAPI、SQLite/JSON 镜像、PyMuPDF、pypdf
- 模型：DeepSeek OpenAI-compatible 接口（问答、翻译、可选 OCR）
- 部署：Docker Compose、Caddy HTTPS；Qoder Sites 承载公开静态站点

## 本地启动

### 后端

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
# source .venv/bin/activate

pip install -e ".[api,ocr]"
```

配置环境变量（不要提交真实密钥）：

```bash
# Agent 默认采用 BYOK：用户在页面提交自己的 API Key，不要求服务器保存 Key。
# LABBOX_LLM_API_KEY=...        # 仅供内部部署的可选服务端 Key
LABBOX_LLM_BASE_URL=https://api.deepseek.com
LABBOX_LLM_MODEL=deepseek-flash
LABBOX_OCR_ENABLED=1
LABBOX_STORAGE_BACKEND=sqlite
LABBOX_ACCESS_TOKEN=...        # 留空则关闭访问码；公开演示使用独立可写数据目录
LABBOX_PUBLIC_DEMO=0           # 0 = 可写演示；1 = 仅浏览 + 问答
LABBOX_DATA_DIR=./runtime/api
```

启动：

```bash
labbox-api
# 或 python -m labbox.api.app
```

- API：http://127.0.0.1:8787
- Swagger：http://127.0.0.1:8787/docs

### 前端

```bash
cd labbox-web
npm ci
npm run dev
```

默认读取 `labbox-web/.env.development`，API 指向 `http://localhost:8787`。生产/公开构建的环境变量见 `.env.production` 与 `.env.sites`。

### 测试

```bash
pytest -q
cd labbox-web && npm test
```

## 公开演示与私有部署

- 私有工作台：设置 `LABBOX_ACCESS_TOKEN`，前端 `VITE_AUTH_MODE=bearer`。
- Agent：未提交用户 API Key 时不会调用模型；页面会提示先配置。Key 保存在当前浏览器会话，并随单次问答请求发送给后端，不写入服务器数据库。
- 公开演示：独立 `public-backend` 服务、`LABBOX_PUBLIC_DEMO=0`、`LABBOX_DATA_DIR=/data-public`；Caddy 将 `/demo-api/*` 转发到该服务。公开演示数据可被访客修改，仅用于体验。
- 公开站点：`labbox-web` 使用 `--mode sites` 构建到 `dist-sites`，Qoder Sites 发布 `dist-sites`，API 指向 `https://chihoyiu.xyz/demo-api`。
- `deploy/.env`、`deploy/runtime*`、`labbox-web/dist*`、Qoder Sites 描述文件均不入库。

## CAJ 说明

- 支持 PDF 封装、KDH、部分 CAJ、带文本层 HN/C8。
- HN/C8 只提取文字，图片/图表不会进入转换后的 PDF。
- 无文本层 HN/C8 会明确返回 `PARSE_CAJ_UNSUPPORTED_FORMAT`，请在知网客户端导出 PDF 后再上传。

## 目录

```text
labbox/                 FastAPI 与领域模块
labbox-web/             React 前端
deploy/                 Docker Compose / Caddy / 环境变量模板
docs/                   数据契约、部署限制、参赛稿与截图
tests/                  后端测试
samples/                合成测试文件
```
