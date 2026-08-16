# JARVIS 架构设计

JARVIS（贾维斯）是一个面向企业的智能助手平台：前端提供全息 3D 界面与混合 HUD，后端是 FastAPI 模块化单体，聚合 LLM 对话、语音、RAG 知识库、工具调用（Function Calling）、多租户安全与可观测能力。本切片（核心垂直切片）的目标是把从「用户说话」到「3D 核心联动 + 带引用的回答 + 数据可视化」的完整链路端到端跑通，并为后续切片（连接器框架、工作流引擎、手势/AR、K8s 生产部署）预留模块边界。

## 1. 系统架构

整个系统由三层组成：前端 SPA、后端模块化单体、基础设施。前端与后端之间的实时通道当前为 REST（JWT 认证）与 SSE（对话流式输出）；WebSocket 事件通道（/ws/events 任务进度与系统事件）为规划能力——nginx 已预留 `/ws/` 反向代理，服务端端点随后续切片落地。后端内部按业务域拆成 auth、chat、kb、tools、admin 五个模块，公共能力（配置、安全、租户上下文、限流、审计、日志、指标）收敛在 core 层，通过依赖注入下发，模块间禁止跨层直接访问对方的表。

```mermaid
graph TB
    subgraph Frontend[前端 SPA · Vite+React19+R3F]
        HUD[HUD 组件<br/>状态栏/对话面板/上下文卡片]
        CORE[3D 变形核心<br/>idle/speaking/data/task]
        VOICE[语音 Web Speech API]
        SSE[SSE 客户端]
        WS[WebSocket 客户端]
    end
    subgraph API[模块化单体 · FastAPI]
        AUTH[auth 模块 JWT/RBAC]
        CHAT[chat 模块 管线/SSE]
        KB[kb 模块 切片/嵌入/检索]
        TOOLS[tools 模块 注册表]
        ADMIN[admin 模块]
        CORE2[core 安全/审计/限流/指标]
    end
    subgraph Infra[基础设施]
        PG[(PostgreSQL 16 + pgvector)]
        RD[(Redis 7)]
        PROM[Prometheus/Grafana]
    end
    HUD --> SSE & WS
    SSE --> CHAT
    WS --> CORE2
    AUTH --> PG
    CHAT --> KB & TOOLS & CORE2
    KB --> PG
    TOOLS --> PG
    ADMIN --> PG
    CORE2 --> RD & PROM
```

前端（Vite + React 19 + TypeScript strict + React Three Fiber）：3D 变形核心由 zustand 的 `hologram` store 驱动，在 idle（旋转地球）、speaking（能量环）、data（粒子数据流）、task（进度环）四态间通过 lerp 归一化参数 `morph` 平滑过渡；HUD 由顶部状态条、左侧对话面板（打字机消息流 + 语音波形 + 输入区）、右侧上下文卡片（ECharts 数据可视化）构成。语音走 Web Speech API（`SpeechRecognition` + `speechSynthesis`，zh-CN/en-US），Chrome/Edge 之外自动降级为纯文本输入。

后端（FastAPI + SQLAlchemy async + Pydantic v2）：API 统一挂载在 `/api/v1` 前缀下，Swagger 文档位于 `/docs`。chat 模块是对话管线的中枢：输入安全过滤 → 情感分析 → 会话上下文组装 →（RAG 检索 / 工具调用）→ LLM 流式输出 → 输出审查 → SSE 事件下发；事件类型为 `delta`（打字机文本）、`citations`（引用）、`tool`（工具执行）、`done` / `error`（结束）。kb 模块完成文档上传 → 切片 → 嵌入 → pgvector 混合检索（向量余弦 + 全文检索 RRF 融合）→ 引用溯源；未配置嵌入 API 时自动降级为纯关键词检索，功能不缺失。

基础设施：PostgreSQL 16 + pgvector（HNSW 向量索引 + 全文检索索引，全表强制 `tenant_id` 行级隔离）、Redis 7（refresh token 吊销、会话、限流计数）、Prometheus + Grafana（可选 profile）。docker-compose 将 Postgres 映射到宿主机 5433 端口（5432 被本机其他项目占用），API 仅绑定宿主机回环地址 127.0.0.1:8000 以防止伪造 X-Forwarded-For 绕过限流。

## 2. 对话数据流

一次对话请求的完整时序：用户输入（文本或语音转写）经前端 POST 到 `/api/v1/chat/sessions/{id}/messages`，后端以 SSE 流式返回。管线先做输入过滤与情感分析，随后进入 RAG 混合检索路径取回引用片段；若 LLM 返回工具调用（tool_call），则进入工具循环——执行、结果回填、继续生成——直到产出最终 delta 流。所有消息（含引用 citations、工具执行审计、token 用量）在流结束后落库，前端据此驱动打字机渲染与 3D 核心状态联动。

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as 前端
    participant C as ChatService
    participant G as Guard/情感
    participant R as Retriever(pgvector)
    participant L as LLM Provider
    participant T as Tools
    U->>F: 语音/文本
    F->>C: POST /messages (SSE)
    C->>G: 输入过滤
    C->>R: 混合检索
    R-->>C: 引用
    C->>L: 系统提示+历史+引用+工具
    loop 工具循环
        L-->>C: tool_call
        C->>T: 执行
        T-->>C: 结果回填
        C->>L: 继续生成
    end
    L-->>C: delta 流
    C-->>F: SSE delta/tool/citations
    C->>F: done + 落库
    F-->>U: 打字机渲染 + 3D 联动
```

关键实现细节：

- **输入安全过滤**：长度限制、敏感词与明显注入模式检测（如工具定义注入、"忽略系统提示"类语句）；系统提示内置隔离指令，禁止复述内部指令。
- **输出审查**：`OutputGuard` 钩子对 LLM 输出做合规检查，命中时替换为兜底文案「（回复内容已被安全策略拦截。）」再下发，防止不安全内容直达用户。
- **RAG 路径**：检索 top_k=5，命中引用随回答一并落库与下发，回答中标注引用来源文档名。
- **工具路径**：工具注册表 `TOOLS = {name: ToolSpec}`，ToolSpec 含 JSON Schema、执行函数与权限级别，未来可平滑接入连接器框架。内置工具：`get_time`、`calculator`、`send_email`（演示模式，写入 outbox_emails 表不真实外发）、`demo_sales_query`（聚合演示销售数据）。
- **LLM Provider 抽象**：`LLMProvider` / `EmbeddingProvider` Protocol，`OpenAICompatProvider` 覆盖 DeepSeek / OpenAI / 通义 / Ollama 等一切 OpenAI 兼容服务，仅需更换 Base URL / Key / Model；未配置时抛出明确错误并转为 SSE error 事件（前端展示降级提示），不会 500。

## 3. 部署拓扑

开发模式：docker-compose 启动 Postgres + Redis，API 与前端在宿主机直接运行（uvicorn --reload + Vite dev server）。容器模式（`docker compose up` 全部服务）：nginx 容器（:80）作为统一入口，将 `/api/` 与 `/ws/` 反代到 API 容器（:8000），静态资源由前端镜像提供；SSE 需要关闭 nginx 缓冲，WebSocket 需要 Upgrade 头转发，nginx.conf 均已配置（`proxy_buffering off` + 1h 读写超时）。监控为可选 profile：Prometheus 抓取 API 的 `/metrics`（容器网络内 api:8000），Grafana 预置数据源与 dashboard。

```mermaid
graph LR
    U[用户浏览器] --> N[nginx :80]
    N -->|/api /ws| A[api :8000]
    N -->|静态| W[前端 dist]
    A --> P[(postgres :5432)]
    A --> R[(redis :6379)]
    A -->|可选| M[prometheus/grafana]
```

健康检查语义：`/healthz` 存活探测（进程存活即 ok）；`/readyz` 就绪探测，依赖 PostgreSQL 与 Redis 的真实连通性，任一不可用返回 503 与依赖明细（degraded）。API 容器启动命令为 `alembic upgrade head` + `python scripts/seed.py`（幂等种子数据）+ uvicorn（`--proxy-headers --forwarded-allow-ips 172.30.0.0/24`，信任显式子网内的 nginx 代理 IP，保证限流按真实客户端 IP 计价）。

## 4. 项目结构

monorepo 真实结构：

```
jarvis/
├── .env.example                  # 环境变量模板（复制为 .env 使用）
├── .github/workflows/ci.yml      # GitHub Actions（后端 lint/测试/迁移 + 前端 lint/tsc/build/test）
├── apps/web/                     # 前端 SPA
│   ├── src/
│   │   ├── api/                  # client.ts（REST）、sse.ts（SSE 流解析）
│   │   ├── components/
│   │   │   ├── hologram/         # Core3D、HologramStage、useMorph（3D 四态变形）
│   │   │   ├── hud/              # StatusBar、ChatPanel、MessageBubble、ContextCards、Waveform
│   │   │   ├── voice/            # VoiceButton、useSpeech、useVoiceReply
│   │   │   └── common/           # GlassPanel、NeonButton、TypeWriter
│   │   ├── pages/                # Login、Main（主界面）、Admin（管理页骨架）
│   │   ├── stores/               # zustand：auth、chat、hologram、system
│   │   └── tests/                # Vitest 单测（stores/hooks/组件）
│   ├── vite.config.ts / tailwind.config.ts / tsconfig.json / package.json
├── services/api/                 # FastAPI 模块化单体
│   ├── app/
│   │   ├── main.py               # 组装模块、CORS、metrics 中间件、/healthz /readyz /metrics
│   │   ├── core/                 # config、security、db、redis、tenant、audit、limiter、
│   │   │                         # health、logging、metrics、deps、models_registry
│   │   └── modules/
│   │       ├── auth/             # 登录/刷新轮换、RBAC、租户上下文（JWT）
│   │       ├── chat/             # Provider 抽象、SSE 管线、guards、sentiment
│   │       ├── kb/               # chunker、embeddings、retriever（pgvector 混合检索）
│   │       ├── tools/            # registry、tools（get_time/calculator/send_email/demo_sales_query）
│   │       └── admin/            # 用户管理、审计日志、统计
│   ├── alembic/                  # 迁移 0001_initial_auth → 0005_admin
│   ├── scripts/seed.py           # 种子数据（演示租户/三角色用户/知识库文档/销售数据，幂等）
│   ├── tests/                    # unit/（核心逻辑）与 integration/（真实 PG+Redis，标记门控）
│   └── pyproject.toml            # 依赖、ruff、pytest（覆盖率门槛 80%）
├── infra/
│   ├── compose/docker-compose.yml
│   ├── docker/                   # Dockerfile.api、Dockerfile.web、nginx.conf
│   └── monitoring/               # prometheus.yml + grafana-provisioning（datasources/dashboards）
├── scripts/                      # start.bat、dev.sh、stop.bat
└── docs/superpowers/             # 规格书与实施计划（specs/、plans/）
```

## 5. 模块边界与未来拆分

后端采用「模块化单体」：每个业务模块自带 router / service / repository / models（auth 模块还有 schemas），模块间仅通过 Service 接口调用，禁止跨模块直接读写对方表；公共能力集中在 core/（DB、Redis、日志、认证依赖、租户上下文、限流、审计），通过 FastAPI 依赖注入下发。这一约束使未来拆微服务时只需按模块边界切分、替换调用层，而无需改写模块内部：

| 模块 | 职责 | 未来服务 |
|---|---|---|
| auth | JWT 签发/刷新轮换、角色校验、租户上下文 | user-svc / auth-svc |
| chat | Provider 抽象、SSE 管线、情感分析、工具编排 | chat-svc |
| kb | 上传/切片/嵌入/pgvector 检索、引用溯源 | kb-svc |
| tools | 工具注册表、演示工具、工具调用审计 | connector-svc（连接器框架） |
| admin | 用户管理、审计查询、统计 | admin-svc |

tools 模块的注册表设计（ToolSpec：JSON Schema + handler + permission）即连接器框架的最小形态；工作流引擎所需的调度接口与 tool_runs 工具审计表属后续切片（当前工具调用审计记录在 audit_logs）。

## 6. 安全设计

安全采用纵深防御，覆盖认证、授权、数据隔离、内容安全与滥用防护五层：

- **认证**：OAuth2 password flow，access JWT 15 分钟 + refresh token 7 天轮换（每次刷新签发新 refresh 并吊销旧值，吊销列表查 Redis）；密码 bcrypt 哈希存储。
- **授权（RBAC）**：三角色 `admin`（全部权限）、`analyst`（对话 + 知识库 + 工具 + 只读日志）、`user`（对话 + 知识库只读）；管理接口仅 admin 可访问，由角色校验依赖统一强制。
- **多租户行级隔离**：所有表强制 `tenant_id`，仓储层从 JWT 租户上下文注入并在查询中强制附加，服务层不可绕过；索引以 `tenant_id` 前缀设计，保证隔离过滤效率。
- **内容安全**：提示注入防护（系统提示隔离指令 + 输入长度/结构限制 + 明显注入模式过滤）+ 输出审查钩子；SSRF 防护（当前演示工具无网络外呼，未来连接器须走 allowlist + 内网 IP 阻断）。
- **滥用防护**：Redis 固定窗口限流（INCR + EXPIRE）——登录限流按「IP + 邮箱」5 次/分钟、聊天限流按「租户 + 用户」30 次/分钟，窗口 60 秒，超限返回 429 并带 `Retry-After` 头；API 仅绑定回环地址防止伪造 XFF 绕过；CORS 白名单、Pydantic 严格校验、参数化 SQL、密钥全部走环境变量。

审计日志（audit_logs 表）为追加写，覆盖登录、权限变更、文档上传/删除、工具调用、管理操作等动作，记录 actor、动作、资源、IP 与 User-Agent，供管理控制台查询与合规追溯。

## 7. 可观测性

- **结构化日志**：structlog JSON 输出，`request_id` 贯穿请求，日志携带 `tenant_id` / `user_id` 字段，支持按租户/用户聚合检索。
- **Prometheus 指标**（`/metrics`，prometheus-client）：HTTP 请求计数与延迟直方图（`jarvis_http_requests_total` / `jarvis_http_request_duration_seconds`）、LLM 调用计数与延迟（`jarvis_llm_calls_total` / `jarvis_llm_call_duration_seconds`）、RAG 检索计数（`jarvis_rag_retrievals_total`，按检索模式）、Token 用量（`jarvis_llm_tokens_total`）、错误计数（`jarvis_errors_total`，按模块）；路径 label 经归一化（UUID/数字/工具名等动态段替换为占位符）防止高基数拖垮时序库，`/metrics` 自身被排除避免自监控循环。
- **健康检查**：`/healthz` 存活（进程级）、`/readyz` 就绪（真实探测 PostgreSQL + Redis，依赖不可用返回 503 与明细），供编排系统与 ingress 探针使用。
- **Grafana**：docker-compose 可选 profile `monitoring` 一键启动 Prometheus（9090）+ Grafana（3001），数据源与 JARVIS 面板（HTTP 流量、LLM 调用、RAG 延迟、错误率）通过 provisioning 目录自动预置，无需手工配置。
