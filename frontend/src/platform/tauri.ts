// Tauri 实现：桥接 @tauri-apps/api（invoke 命令 + 事件订阅），对 platform/index 暴露适配器。
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import type { BackendEventName, PlatformAdapter } from "./index";

/** 把异步的 listen 收口成「同步返回取消函数」——调用方不必关心 Tauri 的异步细节 */
function listenSync(
  name: BackendEventName,
  cb: (payload: unknown) => void,
): () => void {
  let disposed = false;
  let unlisten: UnlistenFn | null = null;
  void listen(`backend:${name}`, (event) => cb(event.payload)).then((fn) => {
    if (disposed)
      fn(); // 订阅完成前就被取消：立刻解绑
    else unlisten = fn;
  });
  return () => {
    disposed = true;
    unlisten?.();
  };
}

export const tauriAdapter: PlatformAdapter = {
  async getApiBaseUrl(): Promise<string> {
    // 就绪前 state 尚未 manage（invoke 会失败）——先试一次，没拿到就等 ready 事件
    let port = await probePort();
    if (port === null) {
      await new Promise<void>((resolve) => {
        const off = listenSync("ready", () => {
          off();
          resolve();
        });
      });
      port = await probePort();
    }
    if (port === null) throw new Error("后端已就绪但拿不到端口");
    return `http://127.0.0.1:${port}`;
  },
  onBackendEvent(name, cb) {
    return listenSync(name, cb as (payload: unknown) => void);
  },
};

async function probePort(): Promise<number | null> {
  try {
    return await invoke<number | null>("backend_port");
  } catch {
    return null; // state 未 manage 时 invoke 抛错，视为未就绪
  }
}
