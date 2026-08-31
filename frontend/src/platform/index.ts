/**
 * 宿主适配层——业务代码对「壳」（Tauri）的全部依赖只存在于本目录。
 *
 * 依赖面两件事：后端地址来源（invoke 向 Rust 壳查询 sidecar 端口）、
 * 原生事件订阅（后端 ready/exit/error/log 的转发）。
 * 增加 Web 端时在此目录补第二个实现，业务代码不变。
 *
 * 约束：`@tauri-apps/api` 只允许出现在本目录。
 */
import { tauriAdapter } from "./tauri";

export interface BackendReadyPayload {
  port: number;
}

export interface BackendErrorPayload {
  /** 启动失败原因 + 已收集的日志片段（排障用） */
  detail: string;
}

export interface BackendLogLine {
  text: string;
  source: "stdout" | "stderr";
}

export type BackendEventName = "ready" | "exit" | "error" | "log";

interface EventPayload {
  ready: BackendReadyPayload | undefined;
  exit: undefined;
  error: BackendErrorPayload | undefined;
  log: BackendLogLine;
}

export interface PlatformAdapter {
  /** sidecar 就绪后的 API 基址，如 "http://127.0.0.1:<port>"（端口动态分配）。就绪前调用会等到 ready 事件再返回。 */
  getApiBaseUrl(): Promise<string>;
  /** 订阅 Rust 壳转发的 backend:* 事件；返回同步取消订阅函数（listen 本身是异步的，这里收口）。 */
  onBackendEvent<N extends BackendEventName>(
    name: N,
    cb: (payload: EventPayload[N]) => void,
  ): () => void;
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: object;
  }
}

function isTauri(): boolean {
  return (
    typeof window !== "undefined" && window.__TAURI_INTERNALS__ !== undefined
  );
}

export const platform: PlatformAdapter = isTauri()
  ? tauriAdapter
  : // 本项目当前只有 Tauri 宿主；Web 端出现时在此补第二个实现
    {
      getApiBaseUrl: () =>
        Promise.reject(
          new Error("当前环境没有 Tauri 宿主（Web 适配层未实现）"),
        ),
      onBackendEvent: () => () => undefined,
    };
