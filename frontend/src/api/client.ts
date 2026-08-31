/**
 * request——封皮解包 + 语义化错误。
 *
 * 后端约定：所有响应统一封皮 {code, message, data}；错误（409/404/410/422/5xx）
 * 的语义在 HTTP 状态码上，body 仍是封皮。这里统一抛 ApiError——
 * 调用方只需 catch 一种错误形状，message 直接可展示。
 */
import type { ApiEnvelope } from "./types";

export class ApiError extends Error {
  constructor(
    /** HTTP 状态码：409 同会话并发 / 404 不存在 / 410 审批已结束 / 422 校验失败… */
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  let envelope: ApiEnvelope<T>;
  try {
    envelope = (await res.json()) as ApiEnvelope<T>;
  } catch {
    throw new ApiError(res.status, `后端返回了无法解析的响应（${res.status}）`);
  }
  if (!res.ok || envelope.code === "fail") {
    throw new ApiError(res.status, envelope.message || "请求失败");
  }
  return envelope.data;
}
