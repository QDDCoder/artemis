// Artemis 桌面客户端 — Tauri 主进程
//
// 职责：
//   1. 拉起 Python 后端 (artemis-desktop 或 source venv)
//   2. 注入 ARTEMIS_*_PATH 指向内置工具链
//   3. 等待后端健康检查通过后显示窗口
//   4. 退出时回收后端进程
//   5. (TODO) 注册码校验 / 托盘 / 单实例

use std::env;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;

use anyhow::{Context, Result};
use tauri::{Emitter, Manager};

mod license;

const BACKEND_PORT: u16 = 18765;
const BACKEND_URL: &str = "http://127.0.0.1:18765/";

/// 全局持有的后端进程句柄
struct BackendHandle(Mutex<Option<Child>>);

#[derive(Clone, serde::Serialize)]
struct BackendError {
    message: String,
}

/// 轮询后端健康检查，最多等待 timeout 秒
fn wait_for_backend(port: u16, timeout: Duration) -> Result<()> {
    let start = std::time::Instant::now();
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()?;
    loop {
        if start.elapsed() > timeout {
            anyhow::bail!("后端启动超时（{}秒）", timeout.as_secs());
        }
        if let Ok(resp) = client.get(format!("http://127.0.0.1:{}/", port)).send() {
            if resp.status().is_success() || resp.status() == 404 {
                return Ok(());
            }
        }
        std::thread::sleep(Duration::from_millis(300));
    }
}

/// 解析后端可执行文件路径
/// 优先级：TAURI_DEV_BACKEND 环境变量 > resources/dist/artemis-desktop
fn resolve_backend_exe(app: &tauri::AppHandle) -> Result<PathBuf> {
    // 开发模式：通过环境变量指定（frozen 二进制或 venv python）
    if let Ok(dev_backend) = env::var("TAURI_DEV_BACKEND") {
        let p = PathBuf::from(dev_backend);
        if p.exists() {
            return Ok(p);
        }
    }
    // 生产模式：sidecar 映射到 resources/dist/artemis-desktop/
    let resource_dir = app.path().resource_dir().context("无法定位资源目录")?;
    let exe_name = if cfg!(windows) {
        "artemis-desktop.exe"
    } else {
        "artemis-desktop"
    };
    Ok(resource_dir
        .join("dist")
        .join("artemis-desktop")
        .join(exe_name))
}

/// 组装启动后端的命令
fn build_backend_command(exe: &PathBuf, port: u16) -> Command {
    let mut cmd = Command::new(exe);
    // 判断是否为 Python 解释器（开发模式用 venv python）
    let is_python = exe
        .file_name()
        .and_then(|n| n.to_str())
        .map(|n| n.contains("python"))
        .unwrap_or(false);

    if is_python {
        cmd.args(["-m", "artemis", "ui"]);
    } else {
        cmd.arg("ui");
    }
    cmd.args([
        "--host",
        "127.0.0.1",
        "--port",
        &port.to_string(),
        "--no-open",
    ]);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    cmd
}

// ===== 注册码相关命令 =====

/// 返回给前端的注册码状态
#[derive(serde::Serialize)]
struct LicenseStatus {
    valid: bool,
    machine_code: String,
    expiry: Option<u64>,
    message: String,
}

fn license_file_path(app: &tauri::AppHandle) -> Result<PathBuf> {
    let config_dir = app.path().app_config_dir().context("无法定位配置目录")?;
    std::fs::create_dir_all(&config_dir).ok();
    Ok(config_dir.join("license.txt"))
}

#[tauri::command]
fn cmd_get_machine_code() -> String {
    license::get_machine_code()
}

#[tauri::command]
fn cmd_get_license_status(app: tauri::AppHandle) -> LicenseStatus {
    let machine_code = license::get_machine_code();
    let license_code = license_file_path(&app)
        .ok()
        .and_then(|p| std::fs::read_to_string(p).ok());
    match license_code {
        Some(code) => match license::verify_license(&code) {
            Ok(expiry) => LicenseStatus {
                valid: true,
                machine_code,
                expiry: Some(expiry),
                message: "已激活".into(),
            },
            Err(e) => LicenseStatus {
                valid: false,
                machine_code,
                expiry: None,
                message: e.to_string(),
            },
        },
        None => LicenseStatus {
            valid: false,
            machine_code,
            expiry: None,
            message: "未激活".into(),
        },
    }
}

#[tauri::command]
fn cmd_activate_license(app: tauri::AppHandle, code: String) -> Result<LicenseStatus, String> {
    let expiry = license::verify_license(&code).map_err(|e| e.to_string())?;
    let path = license_file_path(&app).map_err(|e| e.to_string())?;
    std::fs::write(&path, code.trim()).map_err(|e| e.to_string())?;
    Ok(LicenseStatus {
        valid: true,
        machine_code: license::get_machine_code(),
        expiry: Some(expiry),
        message: "激活成功".into(),
    })
}

fn main() {
    let mut context = tauri::generate_context!();
    context.config_mut().build.frontend_dist = Some(tauri::utils::config::FrontendDist::Url(
        BACKEND_URL.parse().expect("invalid backend URL"),
    ));

    tauri::Builder::default()
        .manage(BackendHandle(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![
            cmd_get_machine_code,
            cmd_get_license_status,
            cmd_activate_license,
        ])
        .setup(|app| {
            let app_handle = app.handle().clone();
            let port = BACKEND_PORT;

            // 解析后端可执行文件
            let backend_exe = match resolve_backend_exe(&app_handle) {
                Ok(p) => p,
                Err(e) => {
                    eprintln!("无法定位后端: {e}");
                    app_handle.emit(
                        "backend-error",
                        BackendError {
                            message: format!("无法定位后端可执行文件: {e}"),
                        },
                    )?;
                    return Ok(());
                }
            };

            // 注入工具链路径（生产模式下 resources/tools）
            if let Ok(res_dir) = app_handle.path().resource_dir() {
                let tools = res_dir.join("resources").join("tools");
                env::set_var(
                    "ARTEMIS_ADB_PATH",
                    tools.join("platform-tools").join(if cfg!(windows) {
                        "adb.exe"
                    } else {
                        "adb"
                    }),
                );
                env::set_var(
                    "ARTEMIS_SCRCPY_PATH",
                    tools.join("scrcpy").join(if cfg!(windows) {
                        "scrcpy.exe"
                    } else {
                        "scrcpy"
                    }),
                );
            }

            // 拉起后端
            let mut cmd = build_backend_command(&backend_exe, port);
            cmd.stdout(Stdio::null()).stderr(Stdio::null());

            let child = match cmd.spawn() {
                Ok(c) => c,
                Err(e) => {
                    eprintln!("启动后端失败: {e}");
                    app_handle.emit(
                        "backend-error",
                        BackendError {
                            message: format!("启动后端失败: {e}"),
                        },
                    )?;
                    return Ok(());
                }
            };

            let pid = child.id();
            app_handle
                .state::<BackendHandle>()
                .0
                .lock()
                .unwrap()
                .replace(child);
            println!(
                "[artemis-desktop] backend started: pid={pid}, port={port}, exe={}",
                backend_exe.display()
            );

            // 同步等待后端就绪（最多 30 秒）
            match wait_for_backend(port, Duration::from_secs(30)) {
                Ok(()) => {
                    println!("[artemis-desktop] backend ready on port {}", port);
                }
                Err(e) => {
                    eprintln!("[artemis-desktop] backend failed: {e}");
                    app_handle.emit(
                        "backend-error",
                        BackendError {
                            message: e.to_string(),
                        },
                    )?;
                    return Ok(());
                }
            }

            // 编程式创建主窗口，直接加载后端 URL
            let _webview = tauri::WebviewWindowBuilder::new(
                &app_handle,
                "main",
                tauri::WebviewUrl::External(BACKEND_URL.parse().unwrap()),
            )
            .title("Artemis")
            .inner_size(1280.0, 800.0)
            .min_inner_size(1024.0, 640.0)
            .build()?;

            Ok(())
        })
        .on_window_event(|window, event| {
            // 主窗口关闭时回收后端
            if let tauri::WindowEvent::Destroyed = event {
                let app = window.app_handle();
                if let Some(mut child) = app.state::<BackendHandle>().0.lock().unwrap().take() {
                    let _ = child.kill();
                    println!("[artemis-desktop] backend killed");
                }
            }
        })
        .run(context)
        .expect("error while running tauri application");
}
