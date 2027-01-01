<div align="center">

# GitStarts

**描述你的想法，找到能直接用上的开源项目**

集「精选榜单发现 → 自然语言语义匹配 → AI 深读对话 → 逐格证据对比 → 决策沉淀与学习生态」于一体的开源方案决策平台

[![在线体验](https://img.shields.io/badge/在线体验-www.gitstars.cn-ff4fa3?logo=googlechrome&logoColor=white)](https://www.gitstars.cn/)
[![Java](https://img.shields.io/badge/Java-17-orange?logo=openjdk&logoColor=white)](https://openjdk.org/)
[![Spring Boot](https://img.shields.io/badge/Spring%20Boot-3.5-6DB33F?logo=springboot&logoColor=white)](https://spring.io/projects/spring-boot)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-LangGraph-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![MySQL](https://img.shields.io/badge/MySQL-8.0-4479A1?logo=mysql&logoColor=white)](https://www.mysql.com/)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)](https://redis.io/)
[![Qdrant](https://img.shields.io/badge/Qdrant-Vector%20DB-DC244C)](https://qdrant.tech/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)

[核心能力](#核心能力) · [核心流程与评测](#核心流程与评测基线) · [系统架构](#系统架构) · [快速开始](#快速开始) · [API 概览](#api-概览) · [文档导航](#文档导航)

</div>

---

## 为什么做 GitStarts

当你有一个想法、想寻找现成的开源方案时，传统搜索和榜单往往面临四个痛点：

| 常见痛点 | GitStarts 的解法 |
|---|---|
| 想法很清晰，但不知道搜什么英文关键词 | 自然语言输入 → 自动结构化（硬条件 / 软偏好 / 排除项）与同品类子问题拆分 |
| 候选仓库太多，只看 Star 容易踩坑 | MySQL 严格硬过滤 + Qdrant 语义召回 + BM25 融合 + 交叉编码精排，输出**可解释的契合度分解** |
| 选型时不知道「到底能不能落地」 | 8 维横向对比矩阵，每个单元格绑定 README / manifest 证据，缺证据明确标注「信息不足」 |
| 调研过程分散，难以复盘与分享 | 想法、收藏备注、AI 对话、对比矩阵统一沉淀，支持只读分享链接与 Markdown 导出 |

---

## 核心能力

### 1. 自然语言语义匹配（`/match` · `POST /ai/match`）
- **需求结构化**：仅抽取用户明确提出的条件，不确定项降级为软偏好，禁止臆造许可证与部署方式。
- **多路混合召回**：MySQL 硬过滤 → 英文 `search_query` 归一化与同品类子问题拆分 → 各子问题走 Qdrant 仓库级召回（覆盖 `readme` / `manifest` / `repo_summary`）→ query 路 0.8 + BM25 0.2 加权 RRF → 前 60 进入 `bge-reranker-v2-m3` 多 query 加权精排。
- **语义主导排序**：最终排序 `rank = 加权 rerank 分数`，高星体量不压过语义相关性；`fit`（`0.8 × semantic + 0.2 × volume`）仅作前端展示，许可证仅作风险提示，每个候选均附带可追溯 README 证据与条件命中明细（`hit / miss / unknown`）。

### 2. AI 深读与多轮对话（`/chat` · `POST /ai/chat/stream`）
- **SSE 流式编排**：支持 `react` / `v2` / `legacy` 引擎切换，集成语义召回（`retrieve_repos`）、README 文档证据（`search_repo_docs`）与元数据检索（`search_repos` / `get_repo` / `get_rank`），本地不足时支持有界 GitHub 联网补充。
- **统一模型网关（`LlmGateway`）**：进程内全局并发控制、429 有界指数退避重试、快慢模型（`chat` / `fast`）物理隔离与显式 `degraded` 降级标记。
- **工作记忆与事实核验**：`chat_v2` 配备 Redis 跨轮工作记忆（`working_memory`）、Token/耗时预算控制（`budget`）、链路追踪（`trace`）与回答核验/恢复机制（`verifier`），同时支持会话断点续跑。

### 3. 逐格证据深度对比（`/compare` · `POST /ai/compare`）
- **8 维固定矩阵**：针对 2–4 个候选项目，从「定位 / 技术栈 / 部署 / 能力覆盖 / 许可 / 活跃度 / 扩展性 / 风险」逐格抽取证据；无证据固定写「信息不足」，单仓失败降级不拖垮整体。
- **高可用与低成本**：支持跨页对比篮（最多 4 个）、Redis checkpoint（1 小时断流续跑）、按文档版本缓存 7 天（命中不扣配额）、差异高亮、证据抽屉、Markdown 导出及可撤销的只读分享页（`/compare/s/{token}`）。

### 4. 精选仓库档案库与多维榜单（`/repos` · `/rank`）
- **Catalog V2 精选语料**：分层采集与审核（高星基石 / 近期活跃 / 近期热点 / 语言补齐），支持仓库中文描述回填、多平台推导（`platforms`）与 GitHub GraphQL 每日批量 Release 刷新。
- **多周期趋势与活跃榜**：涵盖总榜、周/月爆发榜、前沿榜、活跃综合榜（`heat_score` = Star 体量 × 近期推送衰减），详情页内置 **90 天 Star 历史趋势图**、README 摘要与相关推荐，全站支持 `⌘K` 命令面板。

### 5. 个性化沉淀、学习生态与可观测（`/me` · `/ops`）
- **个人资产中心**：收藏与备注、想法管理、对比历史、会话记录、技能/兴趣画像与规则推荐位；支持 Web GitHub OAuth、邮箱验证码登录及移动端多身份绑定，注销账号时原子清理全部个人数据。
- **学习生态**：内置 20 专题 80 题面试题库（进度追踪与断点续练）与 Skill 收藏管理。
- **成本与延迟看板（`/ops`）**：请求级 `ai_metrics` 全链路记录（token / 延迟 / 状态），提供分类型 P95 延迟监控、日预算告警，以及 `alert-worker` 容器与 ERROR 日志飞书巡检推送。

---

## 核心流程与评测基线

```mermaid
flowchart LR
    A[输入自然语言想法] --> B[需求结构化<br/>硬条件 / 软偏好]
    B --> C[英文归一化<br/>同品类子问题拆分]
    C --> D[多路召回<br/>Qdrant 仓库级 + BM25]
    D --> E[加权 RRF 融合<br/>Query 0.8 / BM25 0.2]
    E --> F[交叉编码精排<br/>bge-reranker-v2-m3]
    F --> G[候选清单 3–10<br/>rank = rerank]
    G --> H[选 2–4 个深读]
    H --> I[8 维对比矩阵<br/>逐格绑定证据]
    I --> J[结论 / 收藏 / 分享 / 导出]

    style A fill:#e3f2fd,color:#0d47a1
    style G fill:#e8f5e9,color:#1b5e20
    style I fill:#fff3e0,color:#e65100
    style J fill:#f3e5f5,color:#6a1b9a
```

基于 40 条优化需求数据集（LLM-as-Judge）与 2C2G 服务器实测压测基线（详见 [RAG 最终评测报告](doc/eval/judge40-final.md) 与 [压测报告](doc/eval/rag-loadtest-final.md)）：

| 维度 | 指标 | 实测结果 |
|---|---|---:|
| **召回质量（40 用例）** | Hit@6（至少 1 个严格 match） | **39 / 40 (97.5%)** |
| | Hit@6（至少 1 个 match / partial） | **40 / 40 (100%)** |
| | Recall@6（严格 match / 较首版提升） | **0.375**（+30.7%） |
| | Recall@6（match + partial） | **0.812** |
| | MRR@6（首个严格 match / match+partial） | **0.815 / 0.975** |
| **服务性能（2C2G · 2 并发）** | 有效请求（0 失败、0 降级） | **80 / 80** |
| | SSE 首字延迟 P50 / P95 / P99 | **21 ms / 38 ms / 42 ms** |
| | Top-1 准确率（match + partial） | **40 / 40 (100%)** |
| **工程回归** | `llm-service` 单元测试（含回放与核验） | **336 / 336 通过** |

---

## 系统架构

```mermaid
flowchart TB
    FE[frontend :3000<br/>Next.js 16 · React 19 · shadcn/ui]
    NG[Nginx :80<br/>反代 · IP 限流 · X-Request-Id<br/>/api/internal/** 对外 404]

    subgraph BE_BOX[业务后端 · Spring Boot 3.5]
        BE[backend :8080<br/>账号 / 配额 / 检索 / 采集 / 业务数据]
    end

    subgraph AI_BOX[AI 服务 · Python 3.12 · FastAPI + LangGraph]
        AI[llm-service :8081<br/>LlmGateway · Retrieval · Chat/Match/Compare SSE]
        WK[ingest-worker<br/>README/Manifest 抓取 · 翻译 · 分块 · Embedding]
    end

    AL[alert-worker<br/>容器 & 日志巡检 → 飞书卡片]

    MYSQL[(MySQL 8.0)]
    REDIS[(Redis 7)]
    QDRANT[(Qdrant)]
    GH[GitHub API]
    LLM[模型供应商<br/>OpenAI 兼容 / Rerank / Embedding]

    FE --> NG
    NG -->|/api/**| BE
    NG -->|/ai/**| AI
    AI -->|X-Internal-Token| BE
    WK -->|X-Internal-Token| BE
    BE --> MYSQL
    BE --> REDIS
    AI --> REDIS
    AI --> QDRANT
    AI --> LLM
    WK --> GH
    WK --> QDRANT
    WK --> LLM

    style BE fill:#e8f5e9,color:#1b5e20
    style AI fill:#e3f2fd,color:#0d47a1
    style QDRANT fill:#fff3e0,color:#e65100
```

### 分层职责硬约束

服务边界严格隔离，防止业务逻辑与模型编排耦合：

| 服务 | 职责 | 严格禁止 |
|---|---|---|
| `frontend` | 页面交互、SSE 消费、流式渲染、本地工作台状态 | 持有模型 Key、拼装 Prompt、直连向量库 |
| `backend` | 账号与多身份认证、配额原子账本、仓库采集/检索、业务持久化（唯一 MySQL 出口） | 引入模型 SDK、感知 Prompt 或模型厂商 |
| `llm-service` | 唯一模型出口、`LlmGateway`、统一 RAG 检索管线、Agent/图编排、SSE 输出 | 直连 MySQL、判断业务权限 |
| `ingest-worker` | README/Manifest 抓取清洗、翻译、分块、Embedding 与向量写入 | 直连 MySQL、对外暴露业务 API |
| `alert-worker` | 巡检容器健康状态与 ERROR 日志并推送飞书告警卡片 | 承载业务流量、直连业务库 |

---

## 技术栈

| 层级 | 选型 |
|---|---|
| **前端** | Next.js 16（App Router）· React 19 · TypeScript · Tailwind CSS · shadcn/ui（Radix UI） |
| **业务后端** | Java 17 · Spring Boot 3.5 · MyBatis-Plus · Spring Security · OAuth2 Client · Spring Session Redis |
| **AI 网关与编排** | Python 3.12 · FastAPI · LangGraph · `langchain-openai` · `structlog` · `httpx` |
| **数据与向量存储** | MySQL 8.0 · Redis 7（AOF）· Qdrant 1.x（支持 `on_disk` 与 int8 标量量化） |
| **模型与检索** | 对话：OpenAI 兼容协议（默认 DeepSeek V4 Flash，支持快慢模型分离）<br/>Embedding：默认硅基流动 `BAAI/bge-m3` API（1024 维），可选本地 `fastembed` 离线备用<br/>Rerank：`BAAI/bge-reranker-v2-m3` |
| **部署与运维** | Docker Compose · Nginx · `alert-worker`（飞书告警） |

---

## 快速开始

### 环境要求
- **Docker 部署**：Docker + Docker Compose
- **本地源码开发**：JDK 17、Maven 3.9+、Node.js 20.9+、Python 3.12 + [uv](https://docs.astral.sh/uv/)

### 1. Docker Compose 一键启动

```bash
git clone https://github.com/xxh11432/GitStarts.git
cd GitStarts
cp .env.example .env
```

编辑 `.env`，至少填好以下核心配置（完整项见 [.env.example](.env.example)）：

| 必填项 | 说明 |
|---|---|
| `MYSQL_ROOT_PASSWORD` / `MYSQL_PASSWORD` / `REDIS_PASSWORD` | 数据库与缓存密码 |
| `INTERNAL_TOKEN` | 服务间调用密钥，使用 `openssl rand -hex 32` 生成（留空会导致内部接口 503，AI 能力不可用） |
| `GITHUB_TOKEN` | GitHub PAT，用于仓库采集与 README 拉取限流提升 |
| `AUTH_GITHUB_CLIENT_ID` / `AUTH_GITHUB_CLIENT_SECRET` | Web GitHub OAuth 凭据（回调地址 `http://<host>/api/auth/github/callback`） |
| `LLM_BASE_URL` / `LLM_API_KEY` | 对话模型网关地址与密钥（仅 `llm-service` / `ingest-worker` 可见） |
| `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` | Embedding 与 Rerank 供应商地址与密钥（默认硅基流动 `BAAI/bge-m3`） |

启动全部服务并验证健康状态：

```bash
docker compose up -d --build

# 浏览器访问 http://localhost
curl http://localhost/api/health   # backend + MySQL + Redis 健康状态
curl http://localhost/ai/health    # llm-service + Qdrant 连通性
```

> **低内存部署提示**：默认 `EMBEDDING_PROVIDER=api` 不在进程内加载 ONNX 模型，`llm-service` 与 `ingest-worker` 常驻内存合计约 250 MB；Qdrant 可开启 `QDRANT_ON_DISK=true` 与 `QDRANT_QUANTIZATION_ENABLED=true` 适配 2C2G 机器。切换离线本地模型时设 `EMBEDDING_PROVIDER=fastembed` 并将模型预置至 `model-cache` 卷；更换 Embedding 模型需切换新的 `QDRANT_COLLECTION` 触发全量重建。

### 2. 本地源码开发

```bash
# 1) 后端（:8080）
cd backend && mvn spring-boot:run

# 2) 前端（:3000）
cd frontend && npm install && npm run dev

# 3) AI 网关（:8081）
cd llm-service && uv sync && uv run uvicorn app.main:app --reload --port 8081

# 4) 索引 worker（首次全量建索引，随后按间隔增量同步；可设 INDEX_MAX_REPOS=50 小样本验证）
cd llm-service && uv run python -m worker
```

<details>
<summary><strong>完整环境变量参考（按模块分组展开）</strong></summary>

#### 仓库采集与同步
| 变量 | 说明 |
|---|---|
| `GITHUB_TOKEN` | GitHub PAT，提升 Search / REST / GraphQL 限流 |
| `SYNC_ENABLED` | 是否启用定时采集（本地开发可设 `false`） |
| `SYNC_MAX_REPOS` / `SYNC_INCREMENTAL_BATCH` | 仓库总量目标（默认 3000）/ 每小时增量刷新数（默认 200） |
| `SYNC_APPLICATION_BATCH` / `SYNC_APPLICATION_TOPIC_BATCH` | 新增名额优先给成品项目的条数（默认 1000）/ 单 topic 上限（默认 200） |
| `SYNC_ACTIVE_DAYS` / `SYNC_LANGUAGE_BATCH` | 活跃判定天数（默认 90）/ 每种语言补齐上限（默认 100） |
| `SYNC_RELEASE_REFRESH` | 每日 Release 刷新上限（默认 2000） |

#### 认证、多身份与配额
| 变量 | 说明 |
|---|---|
| `AUTH_GITHUB_CLIENT_ID` / `AUTH_GITHUB_CLIENT_SECRET` | Web GitHub OAuth App 凭据 |
| `AUTH_GITHUB_REDIRECT_URI` / `APP_FRONTEND_URL` | OAuth 回调地址与登录回跳地址 |
| `SESSION_COOKIE_SECURE` | 会话 Cookie 是否仅 HTTPS 发送（生产开启，本地 HTTP 设 `false`） |
| `MOBILE_GITHUB_CLIENT_ID` / `MOBILE_GITHUB_CLIENT_SECRET` / `MOBILE_GITHUB_REDIRECT_URI` | Android 专用 GitHub OAuth 与默认回调，见 [移动登录契约](deploy/mobile-auth.md) |
| `MOBILE_GITHUB_ALLOW_DEBUG` | 默认 `false`，开启后允许已登记的 Debug 回调 |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USERNAME` / `SMTP_PASSWORD` / `SMTP_FROM` | 邮箱验证码发信配置（默认端口 587，要求 STARTTLS） |
| `IDENTITY_LOOKUP_KEY` / `IDENTITY_DATA_KEY` | 两把不同的 Base64 编码 32 字节密钥，用于移动身份查找与加密 |
| `QUOTA_CHAT_DAILY` / `QUOTA_COMPARE_DAILY` | 每日对话 / 深度对比基础额度（默认 30 / 3） |
| `QUOTA_TOKEN_DAILY` / `QUOTA_TOKENS_PER_UNIT` | 单用户日 Token 预算（默认 200000）/ 加权计费步长（默认每 8000 tokens 追扣 1 次） |
| `QUOTA_REAPER_*` / `QUOTA_LEDGER_RETENTION_DAYS` | 超时预留回收阈值与账本保留天数 |

#### LLM 网关、Embedding 与 Qdrant
| 变量 | 说明 |
|---|---|
| `LLM_BASE_URL` / `LLM_API_KEY` | 对话模型网关地址与密钥（仅 `llm-service` / `ingest-worker` 可见） |
| `LLM_CHAT_MODEL` / `LLM_EMBEDDING_MODEL` | 对话与向量模型（默认 `deepseek-v4-flash` + `BAAI/bge-m3`） |
| `LLM_THINKING_MODE` | 思考模式：`auto` / `enabled` / `disabled`（默认 `disabled`，避免 reasoning 挤占正文） |
| `LLM_MAX_CONCURRENCY` | `LlmGateway` 进程内全局并发上限（默认 `2`，429 指数退避重试，耗尽显式标记 `degraded`） |
| `LLM_FAST_MODEL` / `LLM_FAST_BASE_URL` / `LLM_FAST_API_KEY` | 快模型（规划/路由/查询分析/改写）独立配置，留空时逐项回落主模型 |
| `EMBEDDING_PROVIDER` | `api`（默认，硅基流动）或 `fastembed`（本地离线备用） |
| `EMBEDDING_BASE_URL` / `EMBEDDING_API_KEY` / `EMBEDDING_BATCH_SIZE` | Embedding 独立供应商配置与单批文本数（默认 16） |
| `PREWARM_MODELS` | 仅 `fastembed` 模式构建期预置本地模型（默认 `false`） |
| `QDRANT_URL` / `QDRANT_COLLECTION` | 向量库地址与集合名（默认 `repo_chunks`；切换模型请换新集合名） |
| `QDRANT_ON_DISK` / `QDRANT_HNSW_MEMORY` | 向量落盘（默认 `true`）/ HNSW 图内存策略 `cold`·`cached`·`pinned`（默认 `pinned`） |
| `QDRANT_QUANTIZATION_*` | int8 标量量化开关（默认 `false`）、分位数（`0.99`）、内存策略（`pinned`）、`rescore`（`true`）与过采样倍数（`2.0`） |

#### RAG 匹配、对比、AI 对话与索引 Worker
| 变量 | 说明 |
|---|---|
| `RAG_PIPELINE_VERSION` / `RERANK_DOC_MAX_CHARS` | 检索管线版本（`v3` / `v4`，默认 `v3`）/ 重排文档字符上限（默认 1000） |
| `MATCH_RECALL_LIMIT` / `MATCH_KEYWORD_LIMIT` | 单子问题向量召回数与入精排上限（默认 60）/ 单关键词 BM25 上限（默认 60） |
| `MATCH_GROUP_RECALL_ENABLED` / `MATCH_GROUP_SIZE` | Qdrant `group_by=repo_id` 仓库级召回开关与每仓证据条数（默认 `true` / 2） |
| `MATCH_CACHE_VERSION` / `MATCH_CACHE_TTL_SECONDS` | 匹配缓存 key 版本（默认 `v7`）/ 缓存 TTL（默认 600 秒） |
| `RERANK_ENABLED` / `RERANK_MODEL` / `RERANK_BASE_URL` / `RERANK_API_KEY` | 交叉编码精排开关与配置（默认 `BAAI/bge-reranker-v2-m3`，留空复用 Embedding 供应商） |
| `RERANK_BATCH_SIZE` / `RERANK_TIMEOUT_SECONDS` | 重排批次大小（默认 32）/ 超时秒数（默认 20） |
| `COMPARE_EVIDENCE_TOPK` / `COMPARE_TIMEOUT_SECONDS` | 对比每维证据条数（默认 6）/ 单次对比总超时（默认 240 秒） |
| `COMPARE_CACHE_TTL_SECONDS` / `COMPARE_CHECKPOINT_TTL_SECONDS` | 对比结果缓存（默认 7 天）/ 断流 checkpoint（默认 3600 秒） |
| `CHAT_GRAPH_ENGINE` / `CHAT_RECURSION_LIMIT` | 对话编排引擎（`react` / `v2` / `legacy`，默认 `react`）/ ReAct 步数上限（默认 18） |
| `CHAT_MEMORY_TTL_SECONDS` / `CHAT_STRICT_VERIFY_MODE` / `CHAT_RECOVERY_MAX_ROUNDS` | `chat_v2` 工作记忆 TTL（默认 86400s）/ 核验违规处理（`append`·`retry`）/ 单轮恢复次数上限（默认 1） |
| `CHAT_HISTORY_CHAR_BUDGET` / `CHAT_QUERY_REWRITE_ENABLED` | 历史字符预算（默认 12000）/ 条件指代改写开关（默认 `true`） |
| `CHAT_TOOL_TIMEOUT_SECONDS` / `CHAT_RETRIEVE_TIMEOUT_SECONDS` | 元数据与文档工具超时（默认 5s）/ 语义召回超时（默认 12s） |
| `CHAT_RETRIEVE_ENABLED` / `CHAT_RETRIEVE_LIMIT` / `CHAT_DOC_TOOL_ENABLED` | 语义召回开关与条数（默认 `true` / 6）/ README 文档工具开关（默认 `true`） |
| `CHAT_WEB_FALLBACK_*` | 本地召回不足时 GitHub 联网补充策略（默认最多 3 条、超时 4s、0.05 分数惩罚） |
| `CHAT_CHECKPOINT_ENABLED` / `CHAT_CHECKPOINT_TTL_SECONDS` / `CHAT_CHECKPOINT_MAX_VERSIONS` | 对话断点恢复开关（默认 `true`）/ TTL（86400s）/ 单会话版本上限（20） |
| `INDEX_ON_STARTUP` / `INDEX_INTERVAL_MINUTES` / `INDEX_FULL_REBUILD` / `INDEX_MAX_REPOS` | worker 启动首建、增量间隔、强制全量重扫与小样本上限 |
| `INDEX_MANIFESTS_ENABLED` | 是否抓取 `package.json` / `pom.xml` 等关键 manifest 入索引（默认 `true`） |
| `README_TRANSLATE_*` | 非英文 README 翻译开关（默认 `true`）、单次窗口（6000 字符）、回填页大小与间隔 |

#### 内部通信、运维与告警
| 变量 | 说明 |
|---|---|
| `INTERNAL_TOKEN` / `BACKEND_URL` / `API_INTERNAL_URL` | 服务间鉴权令牌与容器内网通信地址 |
| `GITHUB_API_BASE` / `GITHUB_ALLOWED_HOSTS` / `GITHUB_REQUESTS_PER_MINUTE` | 文档抓取地址、SSRF 白名单（仅 `api.github.com` + HTTPS）与分钟限速（默认 60） |
| `REDIS_MAXMEMORY` | Redis 内存上限（默认 `256mb`，`volatile-lru` 淘汰策略） |
| `OPS_GITHUB_LOGINS` | `/ops` 成本看板白名单（逗号分隔，留空全部拒绝） |
| `OPS_DAILY_TOKEN_BUDGET` / `OPS_DAILY_COMPARE_BUDGET` / `OPS_METRICS_RETENTION_DAYS` | 日 Token / 对比预算告警阈值与 `ai_metrics` 保留天数（默认 180） |
| `OPS_P95_CHAT_MS` / `OPS_P95_MATCH_MS` / `OPS_P95_COMPARE_MS` | 分类型 P95 延迟告警阈值（默认 30s / 30s / 180s） |
| `ALERT_WEBHOOK` / `ALERT_SECRET` / `ALERT_ENABLED` / `ALERT_ENV` / `ALERT_INTERVAL_SECONDS` | 飞书机器人告警配置（留空 webhook 时仅巡检不推送，默认 60s 巡检） |

</details>

<details>
<summary><strong>存量数据库升级与迁移说明（全新部署可跳过）</strong></summary>

- **常规增量表与列**：全新部署由 [deploy/init.sql](deploy/init.sql) 一次性初始化；老版本升级重跑 `deploy/init.sql` 即可（所有表均为 `CREATE TABLE IF NOT EXISTS`，且内置幂等补列存储过程，涵盖 `ai_metrics`、`favorites`、`comparisons`、`ideas`、`repo_documents`、`platforms` 与 `latest_release_*` 等）。
- **多身份认证迁移**：启用移动端 OAuth / 邮箱登录前，请按 [deploy/android-identities.md](deploy/android-identities.md) 执行幂等建表与存量 GitHub 身份回填。
- **Catalog V2 切换**：离线构建、影子表校验与切换/回滚步骤见 [deploy/catalog-v2/README.md](deploy/catalog-v2/README.md)。
- **V3 生态扩展（面试题库 / Skill 收藏 / 90 天 Star 快照）**：老库可执行 [deploy/v3-ecosystem/01_ecosystem_schema.sql](deploy/v3-ecosystem/01_ecosystem_schema.sql) 与 `02_seed_interview_bank.sql`（幂等脚本，新库已同步至 `deploy/init.sql`）。

</details>

---

## 目录结构

```text
GitStarts/
├── backend/                     # Spring Boot 3.5 业务后端（Java 17）
│   └── src/main/java/com/githubstars/
│       ├── collector/           # GitHub 分层采集、限流、Release 刷新与调度
│       ├── controller/          # 仓库 / 榜单 / 认证 / 配额 / 收藏 / 对比 / 题库 / 运维 / 内部接口
│       ├── security/            # OAuth2、邮箱与移动登录、Spring Session、CSRF、内部鉴权
│       ├── service/             # 检索（含 BM25）、榜单、快照、题库、配额、缓存
│       ├── mapper/ entity/ dto/ # MyBatis-Plus 持久层与 DTO
│       └── config/              # Redis、线程池、调度、X-Request-Id MDC
├── frontend/                    # Next.js 16 + React 19 前端
│   ├── app/                     # 首页 / rank / repos / chat / match / compare / login / me / ops
│   ├── components/              # Navbar / CommandMenu / StarTrendChart / match / compare / chat / me / ui
│   └── lib/                     # API 封装、SSE 客户端、CSRF 会话、跨页对比篮与类型定义
├── llm-service/                 # Python 3.12 AI 网关与索引 Worker（复用同一镜像）
│   ├── app/
│   │   ├── api/                 # /ai/chat/stream · /ai/match · /ai/compare · /ai/health
│   │   ├── core/                # config · budget · trace · logging · middleware
│   │   ├── clients/             # backend · llm · qdrant · redis · rerank · vector
│   │   ├── retrieval/           # 统一检索管线：query_analyzer · fusion · grader · rerank_pipeline · engine
│   │   ├── graphs/              # chat_v2 · react_executor · working_memory · match_graph · compare_graph
│   │   ├── services/            # llm_gateway · verifier · embedding · intent_routing · metrics · persistence
│   │   └── tools/               # repo_tools · doc_tools
│   ├── worker/                  # python -m worker：fetch_docs · translate · chunk · embed · index · summarize
│   └── tests/                   # 336 项 pytest 单测、回放夹具与 tests/eval 离线评测/压测脚本
├── deploy/                      # init.sql · catalog-v2 · v3-ecosystem · alerting · loadtest · security · HTTPS 示例
├── nginx/nginx.conf             # 反向代理、限流、/api/internal/** 隔离与 X-Request-Id 透传
├── doc/                         # 优化方案与 RAG 评测 / 压测报告
└── docker-compose.yml           # 全栈容器编排
```

---

## API 概览

外部流量统一经 Nginx 转发：业务接口前缀 `/api`，AI 流式接口前缀 `/ai`，内部接口 `/api/internal/**` 对外直接返回 `404`。移动端登录与多身份绑定契约详见 [deploy/mobile-auth.md](deploy/mobile-auth.md)。

### AI 流式接口（`/ai`，需登录）

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/ai/health` | AI 网关与 Qdrant 健康检查 |
| `POST` | `/ai/chat/stream` | AI 深读对话 SSE（事件：`meta` / `status` / `tool` / `repos` / `delta` / `done` / `error`），支持断点续跑与核验 |
| `POST` | `/ai/match` | 语义匹配 SSE（请求 `{ideaId?, rawText?, structured?, limit?}`；事件：`parsed` / `status` / `candidate` / `done` / `error`） |
| `POST` | `/ai/compare` | 8 维深度对比 SSE（请求 `{ideaId?, rawText?, structured?, repoKeys[2–4], force?}`；事件：`plan` / `cell` / `verdict` / `done` / `error`） |

### 核心公开与业务接口（`/api`）

| 分组 | 接口 | 说明 |
|---|---|---|
| **仓库与榜单** | `GET /api/repos` · `/api/repos/{fullName}` · `/api/repos/similar/{fullName}` | 多维搜索筛选（平台 / 语言 / 分类 / 许可 / 排序）、详情与相关推荐 |
| | `GET /api/repos/rank` · `/api/repos/rank/overview` · `/api/meta` | 多周期榜单（总榜 / 趋势 / 新锐 / 活跃 / 前沿）与聚合元数据 |
| | `GET /api/repos/{owner}/{repo}/readme` · `/history?days=7\|30\|90` | README 摘要（按需缓存）与 90 天 Star 历史快照 |
| **认证与账号** | `GET /api/auth/github/login` · `/api/auth/me` · `/api/auth/csrf` · `POST /api/auth/logout` | Web GitHub OAuth 登录、会话查询与退出 |
| | `POST /api/auth/email/{send,verify,register}` · `POST /api/auth/github/{start,exchange,register}` | 邮箱验证码登录注册与移动端 GitHub OAuth |
| | `GET /api/account/identities` · `POST /api/account/email/{send,bind}` · `DELETE /api/account` | 多身份绑定查询、网页邮箱绑定与账号注销清理 |
| **学习生态** | `GET /api/interview/banks` · `/banks/{bankId}/questions` · `/questions` | 公开面试题库（20 专题 80 题） |
| | `GET /api/me/interview/state` · `PUT /progress/{questionId}` · `PUT /last` | 个人刷题进度同步与断点续练 |
| | `GET /api/me/skills/bookmarks` · `PUT\|DELETE /{owner}/{repo}` | Skill 收藏管理 |
| **运维与健康** | `GET /api/ops/metrics?days=7` · `GET /api/health` | 成本与 P95 延迟看板（仅 `OPS_GITHUB_LOGINS`）及容器健康检查 |

<details>
<summary><strong>个人工作台与内部接口清单（点击展开）</strong></summary>

#### 个人资产与配额（需登录，写操作需 CSRF Token）
| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/quota` | 查询今日对话 / 对比剩余额度 |
| `GET` / `POST` / `PATCH` | `/api/ideas` · `/api/ideas/{id}` | 想法与结构化条件的保存、分页查询与编辑 |
| `GET` / `DELETE` | `/api/comparisons` · `/api/comparisons/{id}` | 我的对比历史与删除 |
| `POST` | `/api/comparisons/{id}/share` · `/share/revoke` | 生成/复用或撤销只读分享链接 |
| `GET` | `/api/comparisons/share/{token}` | 只读分享详情（无需登录） |
| `GET` / `POST` / `PATCH` / `DELETE` | `/api/favorites` · `/status` · `/statuses` · `/{id}` | 仓库收藏、批量状态查询与备注维护 |
| `GET` / `PUT` | `/api/profile` · `/api/profile/recommendations` | 技能/兴趣画像与规则推荐位 |
| `GET` / `DELETE` | `/api/conversations` · `/api/conversations/{id}` | AI 会话历史与消息详情 |

#### 服务间内部接口（仅 `X-Internal-Token` 访问，Nginx 对外 404）
- 配额与会话：`POST /api/internal/quota/reserve`、`GET /api/internal/auth/session`、`POST /api/internal/ai-metrics`
- 仓库与索引：`GET /api/internal/repos/{search,rank,{fullName}}`、`POST /api/internal/repos/{batch,search-github}`、`GET /api/internal/index/repos`、`POST /api/internal/repo-documents`、`POST /api/internal/index/mark`
- 持久化写入：`POST /api/internal/{conversations,messages,comparisons}`、`GET|POST|PATCH /api/internal/ideas*`

</details>

---

## 数据模型与安全设计

### 数据与索引
- **MySQL 8.0**：仓库主表与标签（`repositories` / `tags` / `repo_tags` / `repo_star_snapshots` / `sync_logs`）、文档与索引元数据（`repo_documents`）、用户与个人资产（`users` / `user_identities` / `user_profiles` / `ideas` / `comparisons` / `favorites` / `conversations` / `messages`）、配额与监控（`usage_daily` / `quota_ledger` / `ai_metrics`）、学习生态（`interview_banks` / `interview_questions` / `user_question_progress` / `user_interview_state` / `user_skill_bookmarks`）。
- **Qdrant**：`repo_chunks` 集合，1024 维 cosine 向量；按 Markdown 标题切块（400–800 tokens，重叠 80），payload 携带 `repo_id / full_name / language / category / license / platform / stars / pushed_at / chunk_type`（`readme` / `manifest` / `repo_summary`），Point ID 由 `full_name + chunk_hash` 幂等生成。
- **Redis 7（AOF）**：匹配结果缓存 10 分钟、对比结果缓存 7 天、对比 checkpoint 1 小时、对话 checkpoint 与 `chat_v2` 工作记忆 24 小时、榜单与元数据 5 分钟；worker 使用 Redis 分布式锁与游标实现中断续跑。

### 安全与合规
- **密钥隔离**：模型 Key 仅注入 `llm-service` / `ingest-worker`，前端与后端不可见；`/api/internal/**` 外网返回 404。
- **认证与防注入**：会话 Cookie 启用 `HttpOnly + Secure + SameSite=Lax`，写接口强制校验 CSRF Token；README 与用户输入统一按不可信内容处理（清洗 HTML、工具输出包裹隔离、前端 Markdown 禁 raw HTML、链接白名单限 `http(s)`）。
- **抓取与限流防护**：README / manifest 抓取实施 SSRF 主机白名单（仅 `api.github.com` 且强制 HTTPS）；Nginx 按来源 IP 限流（`/ai/` 3r/s、`/api/` 20r/s、README 摘要与登录入口 1r/s）。
- **合规声明**：仅索引公开仓库的元数据与 README 片段并标注原始来源，不复制全文分发，遵循 GitHub API 使用条款。

---

## 文档导航

- **架构与优化方案**
  - [AI Harness 与全链路优化方案](doc/优化文档/AI-Harness与全链路优化方案.md)
  - [RAG 召回优化方案](doc/优化文档/RAG召回优化方案.md)
- **评测与压测报告**
  - [评测口径与复现手册](doc/eval/eval.md)
  - [RAG 40 用例 LLM-as-Judge 最终评测报告](doc/eval/judge40-final.md)
  - [RAG 匹配链路 2C2G 压测报告](doc/eval/rag-loadtest-final.md)
- **部署与迁移指南**
  - [Catalog V2 数据采集与切换说明](deploy/catalog-v2/README.md)
  - [移动端登录与多身份绑定契约](deploy/mobile-auth.md)
  - [多身份表迁移与回填说明](deploy/android-identities.md)
  - [Nginx HTTPS 配置示例](deploy/nginx-https.conf.example)

---

## 贡献与验证

欢迎提交 Issue 讨论选型场景或发起 Pull Request。提交前请确保各模块构建与测试全部通过：

```bash
cd backend && mvn -q test
cd frontend && npm run build
cd llm-service && uv run ruff check && uv run pytest -q
```
