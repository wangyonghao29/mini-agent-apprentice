# agent-backend

agent-apprentice 的后端：FastAPI + 双协议 LLM（OpenAI / Anthropic）+
工具调用 + 写入审批 + PostgreSQL 会话持久化。
按依赖方向分包：core（横切）→ llm / tools / store（能力层）→
agent（编排）→ api（HTTP 边界）。

## 环境要求

- [uv](https://docs.astral.sh/uv/)：Python 环境与依赖管理（Python 本体由 uv 自动安装）
- [just](https://github.com/casey/just)：执行任务命令
- [PostgreSQL](https://www.postgresql.org/download/) 14+
- 一家 LLM 的 API key（OpenAI 兼容端点或 Anthropic）

## 目录结构

```
alembic.ini          # Alembic 配置（连接串由 migrations/env.py 从应用配置读取）
migrations/          # 迁移脚本（versions/ 按日期排列；env.py 挂模型元数据）
src/agent_backend/
├── main.py          # 应用装配：lifespan 启动自动迁移、CORS、路由、异常处理器
├── core/            # 基础设施：所有层都依赖
│   ├── config.py        # 环境配置（pydantic-settings，.env 覆盖默认值）
│   ├── response.py      # ApiResponse 统一响应封皮（code/message/data）
│   └── exceptions.py    # AppException 家族 + 全局异常处理器
├── llm/             # LLM 适配（公开 API 经 __init__ re-export）
│   └── client.py        # LLM 统一入口 + OpenAI/Anthropic 双协议适配（规范格式：Message/ToolCall）
├── tools/           # 工具层（公开 API 经 __init__ re-export）
│   └── registry.py      # Schema+执行体成对定义，TOOLS 列表是唯一事实来源
├── store/           # 数据访问层（公开 API 经 __init__ re-export）
│   ├── models.py        # ORM 模型（alembic autogenerate 的依据）
│   ├── database.py      # engine + 会话工厂
│   ├── conversations.py # 对话 DAO
│   └── messages.py      # 消息 DAO（协议消息 ↔ 表行）
├── agent/           # 智能体循环及其支撑件
│   ├── loop.py          # 主循环：流式调模型 → 执行工具 → 吐 AgentEvent 过程事件
│   ├── context.py       # 上下文预算：token 估算 + 按轮次历史裁剪
│   ├── approvals.py     # 审批状态机：挂起（register）→ 决议（decide）→ 丢弃（discard）
│   └── extensions.py    # 扩展机制：AGENTS.md 注入 + / 命令 + skills
└── api/v1/          # HTTP 端点（挂在 /api/v1 前缀下）
    ├── chat.py           # POST /chat（SSE）、POST /chat/{id}/stop
    ├── conversations.py  # 对话 CRUD + 历史恢复
    ├── approvals.py      # 审批查询/决议
    ├── extensions.py     # 扩展清单（/ 命令 + 技能描述）
    ├── debug.py          # 调试端点：回显一次真实 LLM 流式请求
    └── health.py         # 健康检查
```

一次对话的数据流：`api/v1/chat.py` 守卫并发并落库用户消息 →
`agent/loop.py` 循环（`agent/context.py` 裁剪历史 → `llm` 流式调模型 →
`tools` 执行工具，写入类工具经 `agent/approvals.py` 挂起等用户决议）→
过程事件经 SSE 实时下发 → 每条消息产生即落库（`store`）。

## 快速开始

```bash
just sync     # 安装依赖(uv)
just init     # 生成 .env(已存在则跳过)
just dev      # 启动开发服务(http://127.0.0.1:8000,热重载)
```

编辑 `.env`：

- 补全 LLM API key 等配置，各项说明见 `.env.example` 内注释与下文「配置项」
- `DATABASE_URL` 指向的数据库需已创建（如 `createdb mini_agent`）；
  表结构由首次启动时的迁移自动创建，之后每次启动自动升级到最新版本

## 表结构变更（alembic）

alembic 是唯一的建表/改表机制，不使用 create_all。日常改表：

1. 改 `store/models.py` 里的模型（加列/改约束）；
2. `just revision "给消息表加 parent_id 列"` —— 对比模型与数据库，生成迁移脚本；
3. 检查 `migrations/versions/` 里新生成的文件（autogenerate 只对比结构差异，
   存量数据回填需在迁移里自行补充）；
4. `just migrate` 应用；或重启服务，启动时自动升级。

排查命令：`uv run alembic current`（库当前版本）、`uv run alembic check`
（模型与库是否漂移）、`just downgrade`（回滚一步）。

常用命令：`just lint`（检查）、`just fmt`（自动修复+格式化）、
`just db-shell`（进 psql）、`just --list`（全部命令）。

## 配置项（.env）

| 变量 | 说明 |
|---|---|
| `AGENT_PROVIDER` | `openai`（含 DeepSeek/GLM/Qwen 兼容端点）或 `anthropic` |
| `AGENT_OPENAI_API_KEY` / `AGENT_OPENAI_BASE_URL` / `AGENT_OPENAI_MODEL` | OpenAI 兼容端点配置 |
| `AGENT_ANTHROPIC_API_KEY` / `AGENT_ANTHROPIC_BASE_URL` / `AGENT_ANTHROPIC_MODEL` | Anthropic 配置 |
| `DATABASE_URL` | PostgreSQL 连接串（async 驱动写法 `postgresql+psycopg://`） |
| `DATABASE_ECHO` | 打印 ORM 生成的每条 SQL（调试用） |
| `AGENT_WORKSPACE` | 智能体唯一可读写的目录（文件工具安全边界） |
| `AGENT_CONTEXT_WINDOW` / `AGENT_OUTPUT_RESERVE` | 模型窗口与输出预留（token）；历史预算 = 窗口 − 预留 − 2k 余量，即 trim_history 的裁剪阈值 |
| `AGENT_THINKING` | 思考流开关（默认开）；关闭后 anthropic 协议省参，OpenAI 协议忽略 reasoning 增量 |
| `AGENT_THINKING_BUDGET` | anthropic 协议 thinking 的 budget_tokens（默认 2048，须小于 max_tokens） |

## API

所有响应统一封皮 `{code, message, data}`；`code` 为 `success` / `fail`。
（例外：`POST /chat` 的 SSE 流逐帧下发事件，协议见下文。）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/chat` | 发消息，SSE 返回过程事件流 |
| POST | `/api/v1/chat/{conversation_id}/stop` | 停止运行中的任务 |
| POST | `/api/v1/conversations` | 新建对话 |
| GET | `/api/v1/conversations` | 对话列表（按最近活跃排序） |
| GET | `/api/v1/conversations/{id}/messages` | 历史时间线（协议消息原样还原） |
| DELETE | `/api/v1/conversations/{id}` | 删除对话（CASCADE 带走消息） |
| GET | `/api/v1/approvals/{approval_id}` | 审批详情（`decision: null` = 等待中） |
| POST | `/api/v1/approvals/{approval_id}/decision` | 批准/拒绝，唤醒挂起的循环 |
| GET | `/api/v1/extensions` | 扩展清单（/ 命令模板 + 技能描述） |
| GET | `/api/v1/health` | 健康检查 |

调试端点：`POST /api/v1/debug/llm-echo`（回显一次真实 LLM 流式请求的
完整过程；按 OpenAI 兼容形态构造，`AGENT_PROVIDER=anthropic` 时与
agent 实际请求略有差异）、`GET /api/v1/extensions/agents-md`（查看注入的
各层指令）、`GET /api/v1/extensions/system-suffix`（查看拼进 system 的
扩展后缀）、`GET /api/v1/extensions/skills/{name}/render`（按名渲染技能），
见 `api/v1/debug.py` 与 `api/v1/extensions.py`。

### SSE 事件协议（`POST /chat`）

`data: {"type": ...}` 逐帧下发，前端按 `type` 分发：

| type | 载荷 | 说明 |
|---|---|---|
| `step_start` | `step` | 一步开始（调一次模型 = 一步） |
| `reasoning` | `text` | 推理模型的思考增量，拼接后展示为思考面板；不落库、不回传历史 |
| `delta` | `text` | 文本增量，按序拼接为正文 |
| `tool_call` | `id, name, arguments` | 模型发起工具调用 |
| `approval_required` | `id, tool, arguments, diff` | 写入类工具已拦截，等待用户决议 |
| `approval_result` | `id, approved, timed_out` | 决议结果（超时按拒绝） |
| `tool_result` | `id, content, ok` | 工具执行结果 |
| `error` | `message` | 过程性错误（步数耗尽、超上下文预算等） |
| `interrupted` | — | 用户主动停止 |
| `done` | `steps` | 任务终点，三条终止路径都以它收尾 |

## 扩展机制（AGENTS.md / commands / skills）

同一套约定从多层位置读取（实现见 `agent/extensions.py`）：

| 类型 | workspace 内 | 用户级（所有项目共享） |
|---|---|---|
| 指令 | `AGENTS.md`、`CLAUDE.md` | `~/.agents/AGENTS.md` |
| `/` 命令 | `.agent/commands/*.md`、`.claude/commands/*.md` | `~/.agents/commands/*.md` |
| 技能 | `.agent/skills/<name>/SKILL.md`、`.claude/skills/<name>/SKILL.md` | `~/.agents/skills/<name>/SKILL.md` |

- 指令分层拼进 system prompt（项目层在前、用户级在后）；AGENTS.md 与
  CLAUDE.md 互为软链时正文只注入一次
- 技能与命令同名时按 `.agent` > `.claude` > 用户级取先命中者，项目内可覆盖全局
- 命令可放子目录，相对路径映射为 `:` 命名空间（与 Claude Code 一致：
  `commands/a/test-case.md` → `/a:test-case`）；frontmatter 的 description
  供菜单展示，正文作模板
- `.claude/` 沿用 Claude Code 约定，其中的 commands/skills 直接可用；
  技能正文经 read_skill 工具按需读取注入

每次请求现拼，文件改动即时生效。
