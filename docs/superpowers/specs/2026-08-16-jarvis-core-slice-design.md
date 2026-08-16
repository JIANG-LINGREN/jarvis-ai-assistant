# 贾维斯 JARVIS · 核心垂直切片设计文档

- 日期：2026-08-16
- 状态：已批准（用户 2026-08-16 确认）
- 项目位置：`e:\我的工作文件夹\开发\jarvis`
- 关联记忆：[[enterpriseflow-project]]（复用 FastAPI/Compose/Python 3.11 venv 模式）

---

## 1. 背景与目标

面向企业环境的智能助手平台「贾维斯」，需具备电影《钢铁侠》式的沉浸式全息体验（3D 全息核心、语音对话、实时数据展示），同时满足企业级要求（多租户、RBAC、审计、可观测、安全）。完整规格书为 10 周计划，本次交付其**核心垂直切片**：将核心体验端到端跑通，其余子系统（连接器、工作流、手势/AR、管理后台完整版）预留接口与骨架，后续分批迭代。

**成功标准（本次切片）**：
1. `docker-compose up` 一条命令启动完整系统，含种子数据（演示租户/用户/知识库文档/销售演示数据）
2. 打开 Web 界面即可：文本/语音对话 → LLM 流式回复 + 3D 核心同步动画 + 语音波形
3. 知识库上传文档后，可提问并获得带引用溯源的 RAG 回答
4. LLM 可切换（DeepSeek / OpenAI / 通义 / Ollama），未配置嵌入 API 时 RAG 自动降级为关键词检索，demo 任何环境可跑
5. JWT + RBAC + 多租户行级隔离 + 审计日志 + Prometheus 指标
6. 后端核心模块测试覆盖率 ≥ 80%，前端 lint/tsc/单测通过

## 2. 范围

### 本次交付（In Scope）
- 前端 SPA：3D 变形核心 + 混合 HUD（玻璃+霓虹）+ 对话面板（打字机/波形）+ 上下文卡片 + 顶部状态条
- 语音：Web Speech API 的 ASR/TTS 闭环，含降级
- 对话引擎：LLM Provider 抽象（OpenAI 兼容协议）、SSE 流式、情感分析（规则轻量）、工具调用（Function Calling：get_time / calculator / send_email 演示模式 / demo_sales_query）
- RAG：文档上传 → 切片 → 嵌入 → pgvector 检索（向量+关键词混合）→ 引用溯源；未配置嵌入时降级关键词检索
- 认证：JWT access+refresh 轮换、bcrypt、RBAC（admin/analyst/user）、多租户行级隔离
- 管理接口：用户管理、知识库管理、对话日志查询、审计日志
- 可观测：结构化 JSON 日志、/metrics（Prometheus）、/healthz /readyz
- 部署：docker-compose（api/web/postgres+pgvector/redis，可选 prometheus+grafana profile）+ K8s 参考清单
- 测试与文档：pytest 单测+集成、Vitest、README、架构文档、Swagger 自动 API 文档

### 非目标（留接口，后续阶段）
- 手势控制（MediaPipe Hands）、AR（WebXR）——前端留 `GestureController` / `ARController` 抽象
- 连接器框架完整实现（HTTP/DB/邮件三类示例工具即最小验证，接口按 `Connector` 抽象扩展）
- 工作流引擎（定时任务/事件触发）——本切片仅留 `scheduler` 接口与 `tool_runs` 审计表
- 管理后台完整 UI（本切片只提供管理 API + 前端基础管理页骨架）
- Kafka / 服务网格 / 独立微服务拆分（模块边界已按微服务划分，见 §5）

## 3. 已确认决策（用户批准）

| 决策点 | 结论 |
|---|---|
| 交付范围 | 核心垂直切片 |
| LLM 供应商 | OpenAI 兼容协议多供应商（DeepSeek/OpenAI/通义/Ollama 预设，Base URL+Key 可配） |
| 向量数据库 | pgvector（PostgreSQL 16，HNSW + 行级多租户） |
| 3D 核心形态 | 动态变形（idle=地球 → 对话=能量环 → 数据=粒子流 → 任务=进度环） |
| HUD 风格 | 混合（玻璃面板 + 霓虹描边 + 科技角标） |
| 后端形态 | 模块化单体（模块边界即未来微服务边界） |

## 4. 技术栈

### 前端
- Vite + React 19 + TypeScript strict
- 3D：three + @react-three/fiber + @react-three/drei
- 状态：zustand；样式：Tailwind CSS；动画：framer-motion
- 语音：Web Speech API（`SpeechRecognition` + `speechSynthesis`，zh-CN/en-US）
- 实时：SSE（fetch stream 解析，用于 POST 对话流）+ WebSocket（/ws/events 任务进度与系统事件）
- 图表：ECharts（轻量按需引入，用于右侧上下文卡片数据可视化）

### 后端
- FastAPI + Uvicorn；SQLAlchemy 2（async）+ asyncpg + Alembic
- Pydantic v2（严格校验）；redis-py（缓存/会话/限流）
- LLM 调用：httpx（流式）；嵌入：httpx + 本地降级
- 认证：PyJWT + passlib[bcrypt]；限流：slowapi（Redis 后端）
- 日志：structlog 结构化 JSON；指标：prometheus-client
- 测试：pytest + pytest-asyncio + httpx AsyncClient + Docker 测试库

### 基础设施
- PostgreSQL 16 + pgvector（镜像 `pgvector/pgvector:pg16`）
- Redis 7；docker-compose + K8s 参考清单；GitHub Actions CI

## 5. 总体架构

```
┌─────────────────────────── 前端 SPA ───────────────────────────┐
│  Vite + React 19 + TS strict（3D / HUD / 语音 / 实时）          │
└──────────────────────────────┬────────────────────────────────┘
        REST / SSE(对话流) / WS(任务事件)
┌─────────────────────────── 后端 模块化单体 ────────────────────┐
│  FastAPI + SQLAlchemy async + Pydantic v2                      │
│  modules:                                                     │
│   ├ core   配置/安全/日志/租户上下文/限流/审计                   │
│   ├ auth   JWT+RBAC+多租户 → (未来 user-svc)                   │
│   ├ chat   Provider抽象+SSE+情感分析+工具调用 → (chat-svc)      │
│   ├ kb     上传/切片/嵌入/pgvector检索+引用 → (kb-svc)          │
│   ├ tools  连接器抽象+内置工具(时间/计算/邮件演示/销售演示)      │
│   └ admin  用户/知识库/日志管理+统计 → (admin-svc)              │
└──────┬──────────────┬──────────────┬───────────────────────────┘
  PostgreSQL16+pgvector      Redis 7         Prometheus+Grafana(可选)
```

**模块化单体原则**：
- 每个模块独立目录：`router.py` / `service.py` / `repository.py` / `schemas.py` / `models.py`
- 模块间仅通过 Service 接口调用，禁止跨模块直接读写对方表（未来拆服务只改调用层）
- 公共能力（DB/Redis/日志/认证依赖）在 `core/`，通过依赖注入下发

## 6. 项目结构（monorepo）

```
jarvis/
├── apps/web/                # 前端 SPA
│   ├── src/
│   │   ├── components/      # hud/(StatusBar, ChatPanel, ContextCards, Waveform)
│   │   │                   # hologram/(Core3D, HologramStage, Effects)
│   │   │                   # voice/(useSpeech, VoiceButton, WaveformCanvas)
│   │   │                   # common/(GlassPanel, NeonButton, TypeWriter)
│   │   ├── stores/          # zustand: auth, chat, hologram, system
│   │   ├── api/             # REST/SSE/WS 客户端
│   │   ├── pages/           # Main (主界面), Login, Admin
│   │   └── hooks/           # useSSEStream, useWebSocket, useSpeech
│   ├── vite.config.ts / tailwind / tsconfig
├── services/api/            # FastAPI 模块化单体
│   ├── app/
│   │   ├── main.py          # 组装模块、中间件、异常处理
│   │   ├── core/            # config, security, logging, tenant, audit, limiter
│   │   └── modules/         # auth/ chat/ kb/ tools/ admin/
│   ├── alembic/             # 迁移
│   ├── tests/               # unit/ integration/
│   └── pyproject.toml       # ruff + pytest 配置
├── infra/
│   ├── docker/              # Dockerfile.api, Dockerfile.web, nginx.conf
│   ├── compose/docker-compose.yml (+ docker-compose.prod.yml)
│   ├── k8s/                 # 参考清单（deployment/service/ingress/configmap）
│   └── monitoring/          # prometheus.yml, grafana provisioning
├── scripts/                 # seed.py, dev.sh, start.bat, stop.bat
├── docs/                    # 架构文档、部署手册（本项目中文文档）
└── README.md
```

## 7. 数据模型（PostgreSQL，全表强制 `tenant_id` 行级隔离）

> 所有 UUID 主键默认 `gen_random_uuid()`；所有表带 `created_at`。

- **tenants**: id, name, slug(unique), plan, is_active
- **users**: id, tenant_id→tenants, email, password_hash, display_name, role ENUM(`admin|analyst|user`), locale, is_active, created_at；唯一约束 `(tenant_id, email)`
- **refresh_tokens**: id, user_id, token_hash, expires_at, revoked_at, created_at（轮换+吊销）
- **chat_sessions**: id, tenant_id, user_id, title, provider_config JSONB, created_at, updated_at
- **chat_messages**: id, session_id, tenant_id, role ENUM(`user|assistant|tool|system`), content, sentiment, tool_calls JSONB, citations JSONB, tokens_used, created_at
- **documents**: id, tenant_id, uploader_id, filename, title, content_type, size_bytes, status ENUM(`pending|processing|ready|failed`), chunk_count, error, created_at
- **document_chunks**: id, document_id, tenant_id, chunk_index, content, embedding vector(1024)；HNSW 索引（cosine）+ 全文检索索引；`tenant_id` 前缀索引保证隔离过滤效率
- **tool_runs**: id, tenant_id, user_id, session_id, tool_name, input JSONB, output JSONB, status, latency_ms, created_at（工具调用审计）
- **audit_logs**: id, tenant_id, actor_id, action, resource_type, resource_id, detail JSONB, ip, user_agent, created_at（追加写）
- **user_preferences**: user_id PK, wake_word, language, tone, theme, data JSONB（个性化）
- **outbox_emails**: id, tenant_id, to_email, subject, body, status, created_at（演示邮件工具）

**多租户原则**：所有查询在仓储层强制附加 `tenant_id`（从 JWT 租户上下文注入，服务层不可绕过）；索引均以 `tenant_id` 前缀设计。

## 8. AI 对话管线

### 8.1 Provider 抽象

```python
class LLMProvider(Protocol):
    async def chat_stream(self, messages, tools, **kw) -> AsyncIterator[str]
    async def chat(self, messages, tools, **kw) -> str

class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]
```

- 实现：`OpenAICompatProvider`（OpenAI 兼容协议，覆盖 DeepSeek/OpenAI/通义/Ollama，仅换 Base URL/Key/Model）
- 配置（.env）：`JARVIS_LLM_BASE_URL`、`JARVIS_LLM_API_KEY`、`JARVIS_LLM_MODEL`、`JARVIS_EMBEDDING_*`
- 嵌入未配置 → `KeywordOnlyEmbeddingProvider` 标记 + 检索降级为关键词（pg_trgm + FTS），仍返回引用与上下文

### 8.2 对话流程

```
用户输入
 → 输入安全过滤（长度限制/敏感词/明显注入模式检测）
 → 情感分析（规则打分：positive/negative/neutral/urgent → 影响系统提示语调）
 → 会话上下文组装（最近 N 轮 + 用户偏好 tone/language）
 → 意图判断：RAG 问题？工具调用？普通对话？
   ├ RAG 路径：混合检索（cosine 相似度 + FTS，简单 RRF 融合）top_k=5
   │           → 组装带引用上下文的系统提示 → LLM 流式输出 → 输出审查 → SSE
   └ 工具路径：Function Calling schema → LLM 返回工具调用 → 执行 → 结果回填 → 继续流式
 → 引用（citations JSONB：文档标题+片段）与工具执行记录（tool_runs）落库
 → 会话消息落库（含 tokens_used）
```

### 8.3 工具（Function Calling）

| 工具 | 说明 |
|---|---|
| get_time | 当前时间，无副作用，演示 Function Calling 最小闭环 |
| calculator | 表达式计算，演示参数校验与结果回填 |
| send_email | **演示模式**：写入 outbox_emails 表并记录 tool_runs，不真实外发 |
| demo_sales_query | 查询种子销售数据（按月/产品/区域聚合），演示「查销售数据」任务型对话 + 上下文卡片数据可视化联动 |

工具注册表：`TOOLS = {name: ToolSpec}`，ToolSpec 含 JSON Schema + 执行函数 + 权限级别（未来接连接器框架）。

## 9. 前端设计

### 9.1 主界面布局（混合 HUD）

```
┌──────────── 顶部状态条（系统状态/时间/通知/用户菜单）────────────┐
│  左：对话面板（波形+消息流+输入区）  中央：3D 变形核心  右：上下文卡片 │
│  （收起态 64px，展开态 360px，大屏常驻，小屏可切换）                │
└────────────────────────────────────────────────────────────────┘
```

- **左侧对话面板**：消息流（打字机效果）、输入区（文本 + 语音按钮）、语音波形（说话时渲染）
- **右侧上下文卡片**：当前会话摘要、活跃工具/任务进度、数据可视化（ECharts 销售数据柱状/趋势图，由 demo_sales_query 触发）
- **顶部状态条**：系统在线/服务健康、租户名、时间、通知角标、唤醒词按钮

### 9.2 3D 变形核心（R3F）

- 状态机：`idle`（旋转地球：球体线框 + 随机分布数据光点）→ `speaking`（能量环展开脉冲 + 呼吸）→ `data`（粒子沿数据流曲线运动）→ `task`（外圈进度环弧形填充）
- 变形通过 lerp（归一化参数 `morph` 0→1）驱动几何/材质切换，60fps
- 对话开始/回复流式/任务执行事件由 `hologram` store 驱动状态转换
- 性能：粒子 InstancedMesh（≤2000 实例）、DPR 自适应 clamp、`WebGLRenderingContext` 探测失败时降级 CSS 粒子背景 + 2D 简化核心

### 9.3 语音（Web Speech API）

- `useSpeech` hook：`SpeechRecognition`（lang 按用户偏好 zh-CN/en-US，interimResults 显示中间结果）+ `speechSynthesis`（Windows 自带中文语音）
- 波形：canvas 绘制，由识别状态（speaking/listening）驱动动画（说明：Web Speech TTS 不暴露音频频谱，波形为状态驱动的可视化，视觉真实；接 Azure TTS 后可获得真实频谱——已留 `WaveSource` 抽象）
- 降级链：无 SpeechRecognition（Firefox）→ 隐藏语音按钮仅文本；识别失败 → 提示重试并保留文本输入兜底

### 9.4 实时通信

- SSE：对话请求 POST（带 JWT）→ 流式返回 delta（`{type:"delta"|"citations"|"tool"|"done", data}`），前端 fetch + ReadableStream 解析（事件可分类型渲染：打字机 / 引用卡片 / 工具执行动画 / 上下文卡片更新）
- WS `/ws/events`：任务进度、系统状态推送（JWT 查询参数鉴权）

## 10. API 设计（前缀 /api/v1）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | /auth/login | OAuth2 password → access+refresh |
| POST | /auth/refresh | 刷新轮换 |
| POST | /auth/logout | 吊销 refresh |
| GET | /auth/me | 当前用户+偏好 |
| POST | /chat/sessions | 新建会话 |
| GET | /chat/sessions | 列表（分页） |
| GET | /chat/sessions/{id}/messages | 历史消息 |
| POST | /chat/sessions/{id}/messages | 发送消息 → **SSE 流** |
| POST | /kb/documents | 上传文档（multipart，text/md/pdf） |
| GET | /kb/documents | 列表 + 状态 |
| DELETE | /kb/documents/{id} | 删除（连 chunks） |
| GET | /kb/search?q= | 检索测试 |
| GET | /tools | 工具清单 |
| POST | /tools/{name}/run | 手动执行工具 |
| GET/POST/PATCH | /admin/users | 用户管理（admin） |
| GET | /admin/logs | 审计日志查询（admin） |
| GET | /admin/dashboard/stats | 统计（会话数/消息数/token 用量） |
| GET | /healthz /readyz | 存活/就绪（含依赖探测） |
| GET | /metrics | Prometheus |
| WS | /ws/events | 实时事件 |

角色权限矩阵：`admin`=全部；`analyst`=chat+kb+tools+只读日志；`user`=chat+kb 只读。管理接口仅 `admin`。

## 11. 安全与合规

- 认证：OAuth2 password flow，access JWT 15min + refresh 7d 轮换（吊销列表查 Redis），bcrypt 哈希
- RBAC：依赖 `get_current_user` + 角色校验依赖；租户隔离在仓储层强制（见 §7）
- 提示注入防护：系统提示含隔离指令 + 用户输入长度/结构限制 + 明显注入模式过滤（工具定义注入、忽略系统提示类语句）+ 输出审查钩子（`OutputGuard`，可配白名单模式）
- SSRF 防护：连接器/工具默认禁止任意 URL 外呼（演示工具无网络外呼；未来连接器须走 allowlist + 内网 IP 阻断）
- 限流：slowapi + Redis（登录 5 次/分、对话 30 次/分/用户，可配）
- 审计：audit_logs 追加写（登录、权限变更、文档上传删除、工具调用、管理操作）
- 通用：CORS 白名单、Pydantic 严格校验、参数化 SQL、密钥全部走环境变量、TLS 由 ingress/反代（compose 生产 profile 含 Caddy 自动 HTTPS）

## 12. 可观测性

- structlog JSON 日志（request_id 贯穿、tenant_id/user_id 字段）
- /metrics：HTTP 请求计数/延迟直方图、LLM 调用计数/延迟、RAG 检索延迟、错误率、token 用量
- /healthz /readyz（依赖：PostgreSQL/Redis 探测）
- docker-compose 可选 profile `monitoring`：Prometheus + Grafana（预置 dashboard JSON）

## 13. 部署

- **开发/演示**：`docker-compose up`（web + api + postgres + redis + 自动种子数据）
- **生产参考**：`docker-compose.prod.yml`（Caddy TLS + 资源限制 + 备份提示）+ `infra/k8s/` 参考清单（deployment/service/ingress/configmap/secret，HPA 示例）
- **种子数据**（`scripts/seed.py`）：演示租户 `acme`、admin/analyst/user 三账号、3 篇知识库文档（含公司政策/产品 FAQ）、销售演示数据集（6 个月 × 4 产品 × 3 区域）

## 14. 测试策略

- **后端单测**：LLM provider mock、情感分析、工具执行器、安全过滤、限流、JWT 编解码
- **后端集成**：Docker 测试库（compose profile `test`）跑真实 pgvector：认证流、会话 CRUD、文档上传→切片→嵌入(mock)→检索、工具调用、RBAC 与租户隔离（同数据两租户互不可见）
- **覆盖率**：核心模块（auth/chat/kb）≥ 80%（`--cov` 门槛）
- **前端**：Vitest + Testing Library（stores、hooks、组件渲染）；`tsc --noEmit` 严格通过；ESLint
- **CI（GitHub Actions）**：backend（ruff + pytest + cov）→ frontend（eslint + tsc + vitest + build）→ docker build 冒烟

## 15. 里程碑与验收

| 里程碑 | 内容 | 验收 |
|---|---|---|
| M1 | 仓库骨架、docker-compose、Alembic 初始迁移、JWT 认证、前端脚手架+路由 | 登录/刷新/登出全通，compose 起 4 容器 |
| M2 | 3D 变形核心 + HUD 布局 + SSE 流式对话（LLM 未配 Key 时返回降级提示消息） | 对话打字机流式 + 3D 状态联动 |
| M3 | 语音闭环 + 波形 + 降级链 | Chrome 中语音对话全通 |
| M4 | RAG（上传/切片/嵌入/检索/引用）+ 工具调用 + 上下文卡片数据可视化 | 知识库问答带引用；「查销售数据」出图表 |
| M5 | 管理 API + 审计 + /metrics + 监控 profile | admin 接口可用，指标可抓 |
| M6 | 测试补齐 + README/架构/部署文档 + 种子数据 + CI | 覆盖率达标、CI 绿、README 快速上手 |

## 16. 风险与备选方案

| 风险 | 缓解/备选 |
|---|---|
| Web Speech API 仅 Chrome/Edge 完整支持 | 降级文本输入；未来接 Azure Speech 统一 |
| 国内无稳定 LLM 通道 | 多供应商 Base URL 可配；Ollama 本地兜底 |
| 嵌入 API 未配置 | 自动降级关键词检索，功能不缺失 |
| 办公机无 GPU 3D 卡顿 | InstancedMesh + DPR 自适应 + WebGL 探测降级 2D |
| TTS 无真实频谱 | 状态驱动波形（已声明），留 WaveSource 抽象接 Azure |
| 单体日后膨胀 | 模块接口即服务边界，按 §5 原则拆分 |
