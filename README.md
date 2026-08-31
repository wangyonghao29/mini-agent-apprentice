# agent-apprentice

用于练习 Agent 开发的桌面 AI 智能体项目，实现 agent 的完整链路：工具调用、写入审批、上下文管理、会话持久化与扩展机制。

## 功能特性

- Agent 循环：流式调用模型、执行工具，过程事件经 SSE 实时下发
- 双协议 LLM 适配：OpenAI 兼容端点（DeepSeek / GLM / Qwen 等）与 Anthropic，统一内部消息格式
- 工具调用：时间、精确计算、目录浏览、文件读写与编辑、技能读取（限定 workspace 内，路径越界拒绝）
- 写入审批：写入文件需用户批准，审批卡带 diff 预览，拒绝或超时（默认 10 分钟）作为结果回传给模型
- 上下文管理：token 估算，按轮次裁剪历史，单轮超预算时明确报错
- 会话持久化：PostgreSQL + Alembic（启动时自动迁移），重启后完整还原历史
- 思考流：推理模型的思考增量实时展示
- 扩展机制：AGENTS.md 指令注入、/ 斜杠命令、技能渐进式加载，兼容 `.claude/` 与 `~/.agents/` 约定
- 多会话并行：切换会话时运行中任务在后台继续

## 架构

```mermaid
flowchart TB
    subgraph desktop ["Tauri 2 桌面壳（Rust）"]
        UI["Svelte 5 前端（时间线 / 审批卡 / diff 视图）"]
        SC["后端进程管理（spawn · stdout 就绪探针 · 日志转发 · 进程组清理）"]
    end
    BE["FastAPI 后端（Python）<br/>api → agent → llm / tools / store"]
    PG[("PostgreSQL（会话 / 消息）")]
    LLM["LLM API（OpenAI 兼容 / Anthropic）"]

    UI -->|"HTTP + SSE"| BE
    SC --> BE
    BE --> PG
    BE --> LLM
```

## 环境要求

| 依赖 | 用途 | 安装 |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | 后端 Python 环境与依赖管理（Python 本体由 uv 自动安装） | `brew install uv` 或[官方脚本](https://docs.astral.sh/uv/getting-started/installation/) |
| [just](https://github.com/casey/just) | 执行后端的任务命令（`just dev` 等） | `brew install just` |
| [PostgreSQL](https://www.postgresql.org/download/) 14+ | 持久化会话与消息 | `brew install postgresql@14` 或 Docker |
| [Rust](https://rustup.rs/) | 编译 Tauri 桌面壳 | `brew install rustup` 后 `rustup default stable` |
| Node.js 20.19+ / 22.12+ | 前端构建（Vite 7 要求） | [nodejs.org](https://nodejs.org/) |
| [pnpm](https://pnpm.io/) | 前端依赖管理 | `npm install -g pnpm` |
| LLM API key | OpenAI 兼容端点或 Anthropic | 各平台申请 |

使用 VSCode 时，打开仓库按提示安装工作区推荐扩展即可（[.vscode/extensions.json](.vscode/extensions.json)：Svelte、Tailwind、Prettier、Tauri、Python、Ruff、rust-analyzer 等），保存时格式化已配置好。

> [!NOTE]
> 桌面壳通过 Unix 进程组管理后端 sidecar，当前仅支持 macOS。

## 快速开始

### 1. 启动后端

```bash
cd backend
just sync     # 安装依赖
just init     # 生成 .env
just dev      # 启动开发服务（http://127.0.0.1:8000，热重载）
```

编辑 `backend/.env`：

- 补全 LLM API key 等配置，各项说明见文件内注释与 [backend/README.md](backend/README.md)
- `DATABASE_URL` 指向的数据库需已创建（如 `createdb mini_agent`）；表结构由首次启动时的迁移自动创建

### 2. 启动桌面前端

```bash
cd frontend
pnpm install
pnpm tauri dev       # 拉起桌面应用，自动 spawn 后端 sidecar
```

## 配置

后端配置集中在 `backend/.env`（模板见 [backend/.env.example](backend/.env.example)）

## License

[MIT](LICENSE)
