/** sidecar 连接状态 + 后端日志环形缓冲（只依赖 platform，不碰 @tauri-apps/api）。 */
import { platform } from "@/platform";

export type BackendStatus = "starting" | "ready" | "stopped" | "error";

const MAX_LOG_LINES = 500;

export const backendStore = $state({
  status: "starting" as BackendStatus,
  baseUrl: "",
  logs: [] as { text: string; source: "stdout" | "stderr" }[],
  /** 启动失败/意外退出时的排障信息 */
  errorDetail: "",
});

/**
 * 订阅宿主事件、维护状态；sidecar 就绪时 resolve 出 API 基址。
 * 应用启动调用一次，resolve 后即可开始拉会话列表。
 */
export function initBackend(): Promise<string> {
  platform.onBackendEvent("log", (line) => {
    backendStore.logs.push(line);
    if (backendStore.logs.length > MAX_LOG_LINES) {
      backendStore.logs.splice(0, backendStore.logs.length - MAX_LOG_LINES);
    }
  });
  platform.onBackendEvent("exit", () => {
    backendStore.status = "stopped";
    backendStore.errorDetail = "后端进程意外退出";
  });
  platform.onBackendEvent("error", (payload) => {
    backendStore.status = "error";
    backendStore.errorDetail = payload?.detail ?? "后端启动失败";
  });
  return new Promise<string>((resolve, reject) => {
    platform.onBackendEvent("ready", () => {
      backendStore.status = "ready";
      platform
        .getApiBaseUrl()
        .then((baseUrl) => {
          backendStore.baseUrl = baseUrl;
          resolve(baseUrl);
        })
        .catch(reject);
    });
  });
}
