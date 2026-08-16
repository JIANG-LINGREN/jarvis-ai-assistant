# JARVIS 部署手册

本手册覆盖：开发模式一键启动与手动拆解、环境变量清单、可选监控、生产参考（compose 生产 / Kubernetes）、数据库迁移、备份策略与常见故障排查。

## 1. 前置条件

| 依赖 | 版本/要求 | 用途 |
|---|---|---|
| Docker Desktop | 运行中（WSL2 或 Hyper-V 后端均可） | Postgres、Redis、可选 Prometheus/Grafana |
| Node.js | 24 | 前端安装依赖、开发服务器、构建 |
| Python | 3.11 | 后端本地运行（venv 位于仓库根 `.venv`） |
| Windows | 10+（其他系统可用 Git Bash / 手动方式） | 一键脚本为 Windows batch；Git Bash 用 `scripts/dev.sh` |
| 浏览器 | Chrome / Edge | 语音功能依赖 Web Speech API，其他浏览器自动降级为纯文本 |

首次使用前安装前端依赖：

```bash
cd apps/web && npm install
```

## 2. 开发模式启动

### 2.1 一键启动（推荐）

Windows 直接执行 `scripts/start.bat`（Git Bash 用户先手动起数据库 `docker compose -f infra/compose/docker-compose.yml up -d postgres redis`，再执行 `bash scripts/dev.sh`——dev.sh 只完成迁移+种子+启动后端，需另开终端 `cd apps/web && npm run dev` 启动前端）。start.bat 依次完成：

1. `docker compose -f infra/compose/docker-compose.yml up -d postgres redis` —— 启动 PostgreSQL 16（pgvector）与 Redis 7，含健康检查；
2. 在 `services/api` 下执行 `alembic upgrade head`（迁移到最新）；
3. 执行 `python scripts/seed.py`（幂等种子数据：演示租户 acme、admin/analyst/user 三账号、3 篇知识库文档、演示销售数据集）；
4. 启动后端 `uvicorn app.main:app --reload --port 8000` 与前端 `npm run dev`（两个独立终端窗口）。

启动完成后：

- 前端：http://localhost:5173
- API 文档（Swagger）：http://localhost:8000/docs
- 演示账号：`admin@acme.com` / `Admin@123`

停止开发环境：`scripts/stop.bat`（停容器并关闭两个开发终端窗口）。

### 2.2 手动方式拆解

不依赖一键脚本时，按下面四个步骤自行启动。

**步骤 1 — 配置环境**：复制模板并（可选）填写 LLM Key。注意 `.env` 须位于 `services/api/`（本地进程按当前目录读取 `.env`；根目录 `.env` 仅供 docker compose 容器模式经 env_file 读取）：

```bash
cd services/api
cp ../../.env.example .env
```

**步骤 2 — 启动基础设施**（回到仓库根目录执行）：

```bash
cd ..
docker compose -f infra/compose/docker-compose.yml up -d postgres redis
```

注意：compose 将 Postgres 映射到宿主机 **5433** 端口（本机 5432 已被其他项目占用），Redis 为 6379。

**步骤 3 — 后端（新终端）**：

```bash
cd services/api
export JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis
../../.venv/Scripts/python -m alembic upgrade head
../../.venv/Scripts/python scripts/seed.py
../../.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

Windows cmd 将 `export X=Y` 换成 `set X=Y`；PowerShell 换成 `$env:X="Y"`。

**步骤 4 — 前端（新终端）**：

```bash
cd apps/web
npm run dev
```

## 3. 环境变量清单

所有配置均以 `JARVIS_` 前缀从环境变量或 `.env` 读取（Pydantic Settings）。`.env` 文件**从不入库**，仓库只提交 `.env.example` 模板。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `JARVIS_ENVIRONMENT` | `development` | 运行环境标识 |
| `JARVIS_DATABASE_URL` | `postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis` | PostgreSQL 连接串（注意端口 5433） |
| `JARVIS_REDIS_URL` | `redis://localhost:6379/0` | Redis 连接串 |
| `JARVIS_JWT_SECRET` | `please-change-me-...`（.env.example） | JWT 签名密钥，**生产必须改为强随机值** |
| `JARVIS_LLM_BASE_URL` | 空 | OpenAI 兼容 LLM 地址，如 `https://api.deepseek.com/v1` |
| `JARVIS_LLM_API_KEY` | 空 | LLM API Key（未配置时对话返回降级提示，不影响其他功能） |
| `JARVIS_LLM_MODEL` | `deepseek-chat` | LLM 模型名 |
| `JARVIS_EMBEDDING_BASE_URL` | 空 | 嵌入 API 地址（如 SiliconFlow） |
| `JARVIS_EMBEDDING_API_KEY` | 空 | 嵌入 API Key（未配置时 RAG 自动降级为关键词检索） |
| `JARVIS_EMBEDDING_MODEL` | `BAAI/bge-m3` | 嵌入模型名 |
| `JARVIS_RATE_LIMIT_LOGIN` | `5` | 登录限流：次数/分钟/IP+邮箱 |
| `JARVIS_RATE_LIMIT_CHAT` | `30` | 聊天限流：次数/分钟/租户+用户 |
| `JARVIS_RATE_LIMIT_WINDOW_SECONDS` | `60` | 限流窗口（秒），超限返回 429 并带 `Retry-After` |
| `JARVIS_ACCESS_TOKEN_MINUTES` | `15` | access token 有效期 |
| `JARVIS_REFRESH_TOKEN_DAYS` | `7` | refresh token 有效期（轮换） |
| `JARVIS_CORS_ORIGINS` | `["http://localhost:5173", "http://localhost"]` | CORS 白名单（逗号分隔列表），自定义域名需加入 |
| `JARVIS_SEED_DEMO` | `true` | demo 种子账号开关（公开已知凭据 `admin@acme.com` 等）：仅开发/演示开启；**生产必须显式 `false`**，seed 不落任何公开凭据 |
| `JARVIS_ADMIN_EMAIL` | 空 | 首管理员 bootstrap 用（`scripts/create_admin.py`）：邮箱，可选（也可用 `--email` 参数） |
| `JARVIS_ADMIN_PASSWORD` | 空 | 首管理员 bootstrap 用（`scripts/create_admin.py`）：密码，可选（也可用 `--password` 参数） |

LLM 与嵌入均走 OpenAI 兼容协议，DeepSeek / OpenAI / 通义 / Ollama 等仅需替换 Base URL、Key 与模型名。

## 4. 监控（可选）

docker-compose 内置 `monitoring` profile，一键启动 Prometheus 与 Grafana（面板与数据源自动预置，无需手工配置）：

```bash
docker compose -f infra/compose/docker-compose.yml --profile monitoring up -d prometheus grafana
```

- Prometheus：http://localhost:9090
- Grafana：http://localhost:3001（compose 将容器 3000 映射到宿主机 3001；已预置匿名访问与 JARVIS 面板，登录管理后台的默认账号为 `admin` / `admin`，首次登录建议修改）

Prometheus 每 15 秒抓取 API 的 `/metrics`（容器网络内 `api:8000`）。核心指标：`jarvis_http_requests_total`、`jarvis_http_request_duration_seconds`、`jarvis_llm_calls_total`、`jarvis_llm_call_duration_seconds`、`jarvis_rag_retrievals_total`、`jarvis_llm_tokens_total`、`jarvis_errors_total`。

## 5. 生产部署

> **注**：compose.prod 与 k8s 参考清单随 M6-4 交付，可直接执行（secret.example.yaml 复制为 secret.yaml 并填入真实值，且加入 .gitignore）。

### 5.1 生产参考（docker compose）

生产参考清单位于 `infra/compose/docker-compose.prod.yml`（Caddy 自动 HTTPS 反向代理，TLS 证书自动申请/续期）。流程：

1. 复制 `cp .env.example .env`（compose 模式读取根目录 `.env`；按 §2.2 本地进程方式运行时 `.env` 须位于 `services/api/`），填写真实值（`JARVIS_JWT_SECRET` 改为强随机值、LLM/嵌入 Key、数据库凭据）；**`POSTGRES_PASSWORD` 与 `JARVIS_DOMAIN` 为生产必填键**（compose 插值硬性要求，缺失时启动直接报错）；
2. 启动：

```bash
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml up -d
```

3. Caddy 自动申请/续期 TLS 证书，通过 443 提供 HTTPS；所有数据卷与备份目录按该清单落盘。

> **注**：经反代（Caddy/Ingress）后按 IP 的限流依赖 X-Forwarded-For 信任配置（uvicorn 的 `--proxy-headers --forwarded-allow-ips`），当前参考清单未配置该信任，生产部署需按网络拓扑评估后补配。

> **注**：演示账号 `admin@acme.com` / `Admin@123` 仅当 `JARVIS_SEED_DEMO=true`（开发/演示默认）时由 seed 创建；生产参考清单已显式 `JARVIS_SEED_DEMO=false`，**seed 不创建任何账号**。另外，翻转该开关只会影响后续运行是否创建 demo 账号，**不会清除已存在的 demo 用户**——若在某环境开启过 demo 再关闭，既有账号仍可登录，须自行在管理控制台停用/删除。

#### 首管理员 bootstrap（生产首启必做）

生产（`JARVIS_SEED_DEMO=false`）首启时 seed 只创建默认租户、不创建任何用户；系统没有注册端点、管理控制台需要先登录——**首启建号必须执行一次 `scripts/create_admin.py`**（在默认租户 acme 下 upsert `role="admin"` 账号：不存在则创建、已存在则重置密码，可重复执行；成功消息只打印邮箱与操作类型，绝不回显密码）：

```bash
# 方式一：compose 生产容器内执行
docker compose --env-file .env -f infra/compose/docker-compose.prod.yml exec api \
  python scripts/create_admin.py --email admin@your-domain.com --password '<强密码>'

# 方式二：本地 venv 直连数据库执行（示例 URL 指向 compose 的 5433 端口）
cd services/api
export JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis
../../.venv/Scripts/python scripts/create_admin.py --email admin@your-domain.com --password '<强密码>'
```

邮箱/密码也可省略参数、改用环境变量 `JARVIS_ADMIN_EMAIL` / `JARVIS_ADMIN_PASSWORD`；两者皆无时脚本报错退出（exit 2）。若默认租户不存在（未运行 seed），脚本报错提示先运行 `python scripts/seed.py`（exit 1）。

### 5.2 Kubernetes 参考清单

`infra/k8s/` 提供参考清单（namespace / secret / configmap / api-deployment / api-service / web-deployment / web-service / ingress / hpa），按依赖顺序应用：

```bash
kubectl apply -f infra/k8s/namespace.yaml
kubectl apply -f infra/k8s/secret.yaml
kubectl apply -f infra/k8s/configmap.yaml
kubectl apply -f infra/k8s/api-deployment.yaml
kubectl apply -f infra/k8s/api-service.yaml
kubectl apply -f infra/k8s/web-deployment.yaml
kubectl apply -f infra/k8s/web-service.yaml
kubectl apply -f infra/k8s/ingress.yaml
kubectl apply -f infra/k8s/hpa.yaml
```

密钥处理（重要）：

- `infra/k8s/secret.example.yaml` 是模板，**复制为 `secret.yaml` 后填入真实值**；
- `secret.yaml` **绝不提交**（仓库 .gitignore 已覆盖该路径，本地文件不会被纳入版本控制）；
- `infra/k8s/ingress.yaml` 的 `host` 为 `example.com` 占位，需替换为真实域名；TLS 证书需配合 cert-manager 等方案（参考清单不含证书管理）。

## 6. 数据库迁移

迁移使用 Alembic，版本目录 `services/api/alembic/versions/`（0001 auth → 0005 admin，全库结构）。

本地 venv：

```bash
cd services/api
../../.venv/Scripts/python -m alembic upgrade head
```

容器内（生产/容器化部署）：

```bash
docker exec -it jarvis-api alembic upgrade head
```

回滚（谨慎，先备份）：

```bash
cd services/api
../../.venv/Scripts/python -m alembic downgrade -1
```

API 容器启动命令本身已包含 `alembic upgrade head`，普通重启无需手动迁移。

## 7. 备份策略

建议每日备份并保留 7 天（cron 示例，容器名为 `jarvis-postgres`）：

```cron
# 每日 03:30 导出 jarvis 库到 /backups，保留 7 天
30 3 * * * docker exec jarvis-postgres pg_dump -U jarvis -d jarvis | gzip > /backups/jarvis-$(date +\%F).sql.gz
30 3 * * * find /backups -name "jarvis-*.sql.gz" -mtime +7 -delete
```

生产环境建议同时将备份同步到独立存储（对象存储/异地盘），并定期演练恢复（`pg_restore` 到测试实例验证）。

## 8. 故障排查

| 症状 | 可能原因 | 处理 |
|---|---|---|
| 5433 / 6379 / 5173 / 8000 端口被占用 | 其他进程占用了端口 | 释放端口；或修改 compose 映射与启动命令端口并保持一致 |
| 连接数据库被拒绝（`connection refused`） | Docker 未运行 / postgres 容器未启动 | `docker compose -f infra/compose/docker-compose.yml up -d postgres redis` 后重试；确认 `JARVIS_DATABASE_URL` 端口为 5433 |
| 集成测试启动即报错「只允许连接独立测试库」 | `JARVIS_DATABASE_URL` 未指向 `jarvis_test` | 先创建测试库 `jarvis_test`（5433），并设置 `JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis_test`；**绝不能让集成测试跑在开发库 jarvis 上**（测试会 TRUNCATE 全部表）；建库与迁移的完整前置条件见 README「测试」章节 |
| 对话返回「未配置」提示/模拟回复 | LLM 未配置 | 在 `services/api/.env` 填写 `JARVIS_LLM_BASE_URL` / `JARVIS_LLM_API_KEY`（docker compose 容器模式为根目录 `.env`）后重启 API；RAG 无嵌入 Key 时自动降级关键词检索，属正常行为 |
| 语音按钮不可用或无声 | 浏览器不支持（非 Chrome/Edge）或生产环境非 HTTPS | 换用 Chrome/Edge；生产环境必须 HTTPS（localhost 可豁免）；检查麦克风权限 |
| 请求返回 429 | 触发限流（登录 5 次/分钟/IP+邮箱，聊天 30 次/分钟/用户） | 等待窗口重置，响应头 `Retry-After` 给出秒数 |
| 前端 5173 请求被 CORS 拦截 | 前端地址不在 CORS 白名单 | 默认白名单含 `http://localhost:5173`；自定义域名需配置 `JARVIS_CORS_ORIGINS` |
| 容器内 API 与前端无法互通 | nginx 反代未生效 | nginx 容器依赖 api 容器启动；检查 `docker compose -f infra/compose/docker-compose.yml logs web` |
