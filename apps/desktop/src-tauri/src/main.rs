// Artemis 桌面客户端 — Tauri 主进程
// 职责：
//   1. 授权校验（机器码 + 注册码验签）
//   2. 拉起/守护 Python sidecar (artemis-desktop.exe)
//   3. 注入 ARTEMIS_*_PATH 环境变量指向内置工具链
//   4. 窗口 / 托盘 / 单实例 / 生命周期

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::env;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use anyhow::{Context, Result};
use tauri::Manager;
use tauri_plugin_shell::ShellExt;

/// 全局持有的后端进程句柄
struct BackendHandle(Mutex<Option<Child>>);

/// 采集机器码（CPU + 主板 + 系统盘序列号哈希）
#[tauri::command]
fn get_machine_code() -> String {
    // TODO: 用 sysinfo 采集硬件指纹并 SHA256
    // 此处返回占位，正式实现见 license 模块
    "MACHINE-CODE-PLACEHOLDER".to_string()
}

/// 校验注册码（离线 Ed25519 验签）
#[tauri::command]
fn verify_license(license: String) -> bool {
    // TODO: 用内置公钥验签 license，校验 payload 中的机器码匹配
    // 正式实现见 license 模块
    !license.is_empty()
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(BackendHandle(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![get_machine_code, verify_license])
        .setup(|app| {
            let app_handle = app.handle().clone();

            // 定位后端可执行文件与资源目录
            let backend_dir = app
                .path()
                .resource_dir()
                .map(|p| p.join("backend"))
                .context("无法定位资源目录")?;

            let backend_exe = backend_dir.join("artemis-desktop.exe");
            let tools_dir = backend_dir.join("resources").join("tools");

            // 注入工具链路径（Tier 1，优先于系统 PATH）
            env::set_var(
                "ARTEMIS_ADB_PATH",
                tools_dir.join("platform-tools").join("adb.exe"),
            );
            env::set_var(
                "ARTEMIS_SCRCPY_PATH",
                tools_dir.join("scrcpy").join("scrcpy.exe"),
            );

            // 拉起后端 daemon（动态端口）
            let port = pick_free_port();
            let child = Command::new(&backend_exe)
                .args(["ui", "--host", "127.0.0.1", "--port", &port.to_string(), "--no-open"])
                .current_dir(&backend_dir)
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
                .with_context(|| format!("启动后端失败: {}", backend_exe.display()))?;

            app_handle.state::<BackendHandle>().0.lock().unwrap().replace(child);
            println!("backend started on port {}", port);

            // TODO: 等待后端健康检查通过后再显示窗口
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

/// 选一个空闲端口（简易实现，避免固定 8000 冲突）
fn pick_free_port() -> u16 {
    use std::net::TcpListener;
    TcpListener::bind("127.0.0.1:0")
        .map(|l| l.local_addr().unwrap().port())
        .unwrap_or(8000)
}
