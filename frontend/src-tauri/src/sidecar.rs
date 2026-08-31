//! Python sidecar 进程管理：spawn / 就绪探测 / 日志转发 / 进程组清理。
//! 把子进程当作需要健康检查、超时与降级处理的外部依赖来管理。
//!
//! 就绪判定用 stdout 探针（"AGENT_BACKEND_READY"）：那行日志证明 lifespan 的
//! 迁移等资源初始化全部完成，比「端口能连」更可靠。
//! macOS 杀进程树：spawn 时 `process_group(0)` 让 uv 自立进程组（它会再 fork
//! python 子进程），退出时 `kill(-pgid, SIGKILL)`——只杀 uv 本体会留孤儿。
//! 进程组与 PATH 处理均为 Unix 专有，本模块（乃至桌面壳）当前仅支持 macOS。

use std::collections::VecDeque;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::{Arc, Mutex};

use serde_json::json;
use tauri::Emitter;
use tokio::io::{AsyncBufReadExt, AsyncRead, BufReader};
use tokio::process::{Child, Command};
use tokio::sync::oneshot;
use tokio::time::{timeout, Duration};

const READY_PROBE: &str = "AGENT_BACKEND_READY";
const START_TIMEOUT: Duration = Duration::from_secs(15);
const MAX_LOG_LINES: usize = 1000;

pub struct Sidecar {
    /// 进程组组长 pid（= uv 本体 pid；杀组即杀整棵进程树）。0 = 启动失败无进程
    pgid: i32,
    port: Option<u16>,
    logs: Arc<Mutex<VecDeque<String>>>,
}

impl Sidecar {
    /// 启动并探测就绪。成功：emit("backend:ready", { port })；
    /// 超时/早退：杀组并 emit("backend:error", { detail })（附日志片段）。
    pub async fn start(handle: &tauri::AppHandle) -> Self {
        let port = free_port();
        let logs = Arc::new(Mutex::new(VecDeque::<String>::new()));

        let mut child = match spawn_backend(port) {
            Ok(child) => child,
            Err(e) => {
                handle
                    .emit(
                        "backend:error",
                        json!({ "detail": format!("无法启动后端进程: {e}") }),
                    )
                    .ok();
                return Self { pgid: 0, port: None, logs };
            }
        };
        // tokio 的 id() 在进程已回收后拿不到 pid（返回 None）；0 = 无进程可杀
        let pgid = child.id().unwrap_or(0) as i32;
        let this = Self { pgid, port: None, logs: logs.clone() };

        let (ready_tx, ready_rx) = oneshot::channel::<u16>();
        if let Some(stdout) = child.stdout.take() {
            spawn_stream_task(handle.clone(), logs.clone(), stdout, "stdout", Some((port, ready_tx)));
        }
        if let Some(stderr) = child.stderr.take() {
            spawn_stream_task(handle.clone(), logs.clone(), stderr, "stderr", None);
        }
        // 意外退出监听：子进程结束即通知前端（正常退出路径见 RunEvent::Exit 的主动 kill）
        let exit_handle = handle.clone();
        tokio::spawn(async move {
            let _ = child.wait().await;
            exit_handle.emit("backend:exit", ()).ok();
        });

        match timeout(START_TIMEOUT, ready_rx).await {
            Ok(Ok(p)) => {
                handle.emit("backend:ready", json!({ "port": p })).ok();
                Self { port: Some(p), ..this }
            }
            Ok(Err(_)) => {
                // stdout 先于探针关闭 = 进程早退（原因在日志里，wait 任务已发 exit）
                this.fail(handle, "后端进程启动后立即退出".into())
            }
            Err(_) => this.fail(handle, format!("后端 {START_TIMEOUT:?} 内未就绪")),
        }
    }

    /// 就绪端口；未就绪/失败返回 None（state manage 发生在 start 完成后，
    /// 所以 ready 事件之前的 invoke 拿不到 state——前端适配层先等事件再取）
    pub fn port(&self) -> Option<u16> {
        self.port
    }

    /// 杀整个进程组（RunEvent::Exit 时调用）
    pub fn kill(&self) {
        if self.pgid > 0 {
            unsafe { libc::kill(-self.pgid, libc::SIGKILL) };
        }
    }

    fn fail(self, handle: &tauri::AppHandle, reason: String) -> Self {
        self.kill();
        let tail = self
            .logs
            .lock()
            .map(|mut logs| {
                while logs.len() > 30 {
                    logs.pop_front();
                }
                logs.iter().cloned().collect::<Vec<_>>().join("\n")
            })
            .unwrap_or_default();
        handle
            .emit("backend:error", json!({ "detail": format!("{reason}\n{tail}") }))
            .ok();
        Self { port: None, ..self }
    }
}

/// 逐行读子进程输出：入环形缓冲 + emit("backend:log")；
/// stdout 兼任就绪探测（探针行命中时经 oneshot 通知，只发一次）
fn spawn_stream_task<R>(
    handle: tauri::AppHandle,
    logs: Arc<Mutex<VecDeque<String>>>,
    stream: R,
    source: &'static str,
    ready: Option<(u16, oneshot::Sender<u16>)>,
) where
    R: AsyncRead + Unpin + Send + 'static,
{
    tokio::spawn(async move {
        let mut lines = BufReader::new(stream).lines();
        let mut ready = ready;
        while let Ok(Some(raw)) = lines.next_line().await {
            let line = raw.trim_end_matches('\r');
            if let Some((port, tx)) = ready.take() {
                if line.contains(READY_PROBE) {
                    let _ = tx.send(port);
                } else {
                    // 还没就绪，放回去继续等下一行
                    ready = Some((port, tx));
                }
            }
            if let Ok(mut buf) = logs.lock() {
                buf.push_back(line.to_string());
                if buf.len() > MAX_LOG_LINES {
                    buf.pop_front();
                }
            }
            handle
                .emit("backend:log", json!({ "text": line, "source": source }))
                .ok();
        }
    });
}

fn spawn_backend(port: u16) -> std::io::Result<Child> {
    // src 布局：uvicorn 目标是包路径 agent_backend.main:app（不是 main:app）
    let mut cmd = Command::new("uv");
    cmd.args([
        "run",
        "uvicorn",
        "agent_backend.main:app",
        "--port",
        &port.to_string(),
    ])
    .current_dir(backend_dir())
    .env("PATH", homebrew_path())
    .stdin(Stdio::null())
    .stdout(Stdio::piped())
    .stderr(Stdio::piped());
    // GUI 应用的 PATH 是 launchd 精简版（无 Homebrew 目录），上面已补进 env
    use std::os::unix::process::CommandExt;
    cmd.as_std_mut().process_group(0);
    cmd.spawn()
}

/// src-tauri/ 的上两级 = backend/（含 pyproject.toml；cwd 错了 uv 会现场建空环境）
fn backend_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../backend")
}

fn homebrew_path() -> String {
    // Homebrew 目录为 macOS 硬编码（Apple Silicon 在前）;GUI 应用继承的 PATH
    // 缺这些目录,uv/psycopg 等可能拉不起来
    let path = std::env::var("PATH").unwrap_or_default();
    format!("{path}:/opt/homebrew/bin:/usr/local/bin")
}

/// 随机空闲端口：bind(:0) 拿端口后立即释放给 uvicorn 用——不写死端口避免多开冲突
fn free_port() -> u16 {
    std::net::TcpListener::bind("127.0.0.1:0")
        .and_then(|l| l.local_addr())
        .map(|addr| addr.port())
        // 兜底:系统调用失败时退回 8000(与 just dev 默认端口一致,冲突时后端起不来,
        // 错误会经 backend:error 透出)
        .unwrap_or(8000)
}
