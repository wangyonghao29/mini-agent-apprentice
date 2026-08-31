# agent-apprentice frontend

agent-apprentice 的桌面端：Tauri 2 + Svelte 5（runes）+ Tailwind v4 + shadcn-svelte

## 环境要求

- [Rust](https://rustup.rs/)：编译 Tauri 壳
- Node.js 20.19+ / 22.12+（Vite 7 要求）与 [pnpm](https://pnpm.io/)
- [uv](https://docs.astral.sh/uv/)：sidecar 用 `uv run uvicorn` 拉起后端
- 后端目录位于 `../backend`，其 `.env` 已配置（数据库、API key 等）

## 快速开始

```bash
pnpm install
pnpm tauri dev       # 拉起桌面应用，自动 spawn 后端 sidecar
```

Rust 壳负责后端进程管理：spawn Python sidecar → 监听 stdout 探针
（`AGENT_BACKEND_READY`）判定就绪 → 把端口交给前端；退出时按进程组
终止整棵进程树。

> [!NOTE]
> 进程管理使用 Unix 进程组 API，当前仅支持 macOS。

## 图标

`app-icon/source.png` 是应用图标的源文件：修改后运行
`pnpm tauri icon app-icon/source.png` 重新生成 `src-tauri/icons/` 下
各平台图标（勿手工编辑 icons/ 内的生成物）。

## 常用命令

| 命令             | 说明                                              |
| ---------------- | ------------------------------------------------- |
| `pnpm tauri dev` | 桌面应用开发模式（含 sidecar）                    |
| `pnpm dev`       | 仅启动前端 Vite（无 Tauri 宿主，取不到后端地址）  |
| `pnpm check`     | svelte-check 类型检查                             |
| `pnpm build`     | 前端产物构建（打包桌面应用用 `pnpm tauri build`） |

## 目录结构（`src/` 按领域划分，别名 `@` → src）

- `platform/` — 宿主适配层（业务代码对 Tauri 的唯一依赖面）
- `api/` — 后端契约层（REST 端点 + 手写 SSE + 契约类型）
- `timeline/` — 时间线纯函数模型（实时 reducer 与历史还原共用）
- `stores/` — 全局状态（runes `.svelte.ts`）
- `components/chat/` — 业务组件；`components/ui/` — shadcn-svelte 组件源码
- `src-tauri/src/sidecar.rs` — Python sidecar 进程管理（Rust 壳的唯一职责）
