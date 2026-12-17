// 注册码系统：机器码采集 + Ed25519 验签
//
// 机器码 = SHA256(平台硬件标识 + 主机名) 的前 16 字节 hex
// Windows 使用注册表 MachineGuid；Linux 使用 CPU、主板和磁盘序列号。
// 注册码格式: BASE64( machine_code | expiry_unix | ed25519_signature )
//   其中 machine_code 为 32 字符 hex，expiry 为 10 位数字，签名为 64 字节

use anyhow::{Context, Result};
use base64::engine::general_purpose::STANDARD as B64;
use base64::Engine;
use ed25519_dalek::{Signature, Signer, Verifier, VerifyingKey};
use sha2::{Digest, Sha256};
use std::fs;
use std::time::{SystemTime, UNIX_EPOCH};

/// 内嵌公钥（分发方私钥对应的公钥）
const PUBLIC_KEY_BYTES: [u8; 32] = [
    0x78, 0x7c, 0x75, 0xc8, 0x41, 0xe2, 0x4d, 0xa4,
    0x91, 0xa1, 0x51, 0x32, 0xdd, 0x21, 0x89, 0x48,
    0xb9, 0xfe, 0xf5, 0x9b, 0x65, 0x83, 0x80, 0xd4,
    0xa4, 0x23, 0x22, 0x41, 0x6b, 0xf6, 0x8b, 0x20,
];

/// 采集本机机器码
pub fn get_machine_code() -> String {
    let mut hasher = Sha256::new();

    // CPU 信息
    if let Ok(cpuinfo) = fs::read_to_string("/proc/cpuinfo") {
        for line in cpuinfo.lines() {
            if line.starts_with("model name") || line.starts_with("cpu family") {
                hasher.update(line.as_bytes());
                break;
            }
        }
    }

    // 主板序列号
    if let Ok(serial) = fs::read_to_string("/sys/class/dmi/id/board_serial") {
        hasher.update(serial.trim().as_bytes());
    } else if let Ok(product) = fs::read_to_string("/sys/class/dmi/id/product_uuid") {
        hasher.update(product.trim().as_bytes());
    }

    // 磁盘序列号（取第一个块设备）
    if let Ok(entries) = fs::read_dir("/sys/block") {
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            if name.starts_with("sd") || name.starts_with("nvme") || name.starts_with("vd") {
                if let Ok(serial) = fs::read_to_string(format!("/sys/block/{}/device/serial", name)) {
                    hasher.update(serial.trim().as_bytes());
                } else if let Ok(wwid) = fs::read_to_string(format!("/sys/block/{}/device/wwid", name)) {
                    hasher.update(wwid.trim().as_bytes());
                }
                break;
            }
        }
    }

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;

        if let Ok(output) = std::process::Command::new("reg.exe")
            .args([
                "query",
                r"HKLM\SOFTWARE\Microsoft\Cryptography",
                "/v",
                "MachineGuid",
            ])
            .creation_flags(0x08000000)
            .output()
        {
            if output.status.success() {
                let registry_output = String::from_utf8_lossy(&output.stdout);
                if let Some(machine_guid) = registry_output
                    .lines()
                    .find(|line| line.trim_start().starts_with("MachineGuid"))
                    .and_then(|line| line.split_whitespace().last())
                {
                    hasher.update(machine_guid.as_bytes());
                }
            }
        }
    }

    // 主机名（兜底）
    if let Ok(hostname) = hostname::get() {
        hasher.update(hostname.to_string_lossy().as_bytes());
    }

    let hash = hasher.finalize();
    // 取前 8 字节 = 16 hex 字符，便于人工输入
    hex::encode(&hash[..8]).to_uppercase()
}

/// 解析并验证注册码
/// 返回过期时间戳（秒），验证失败返回错误
///
/// 注册码格式: BASE64( machine_code(16 chars) | expiry_unix(10 digits) | ed25519_signature(64 bytes) )
/// 总长度 = 16 + 10 + 64 = 90 bytes
pub fn verify_license(license_code: &str) -> Result<u64> {
    // 去空白
    let code = license_code.trim();
    let decoded = B64.decode(code).context("注册码不是合法的 Base64")?;

    if decoded.len() != 90 {
        anyhow::bail!("注册码长度不正确（需要 90 字节，实际 {}）", decoded.len());
    }

    let machine_code = std::str::from_utf8(&decoded[..16])
        .context("机器码字段不是合法 UTF-8")?;
    let expiry_str = std::str::from_utf8(&decoded[16..26])
        .context("过期时间字段不是合法 UTF-8")?;
    let signature_bytes = &decoded[26..90];

    // 验证机器码匹配
    let local_machine_code = get_machine_code();
    if machine_code != local_machine_code {
        anyhow::bail!(
            "机器码不匹配（本机: {}, 注册码: {}）",
            local_machine_code,
            machine_code
        );
    }

    // 解析过期时间
    let expiry: u64 = expiry_str.parse().context("过期时间不是合法数字")?;
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_secs();
    if expiry < now {
        anyhow::bail!("注册码已过期");
    }

    // 验证签名
    let public_key = VerifyingKey::from_bytes(&PUBLIC_KEY_BYTES)
        .context("内嵌公钥无效")?;
    let signature = Signature::from_bytes(signature_bytes.try_into().unwrap());

    // 签名内容 = machine_code(16) + expiry(10) = 26 bytes
    let mut signed_data = Vec::with_capacity(26);
    signed_data.extend_from_slice(&decoded[..26]);

    public_key
        .verify(&signed_data, &signature)
        .context("注册码签名无效")?;

    Ok(expiry)
}

/// 生成注册码（仅分发方使用，需要私钥）
/// 此函数仅用于参考，实际分发由独立工具完成
#[allow(dead_code)]
pub fn generate_license_example(machine_code: &str, expiry: u64, signing_key: &ed25519_dalek::SigningKey) -> String {
    let mut data = Vec::with_capacity(26);
    data.extend_from_slice(machine_code.as_bytes());
    data.extend_from_slice(format!("{:010}", expiry).as_bytes());

    let signature = signing_key.sign(&data);

    let mut full = data;
    full.extend_from_slice(&signature.to_bytes());
    B64.encode(&full)
}

#[cfg(test)]
mod tests {
    use super::*;
    use ed25519_dalek::SigningKey;

    #[test]
    fn test_machine_code_stable() {
        let a = get_machine_code();
        let b = get_machine_code();
        assert_eq!(a, b);
        assert_eq!(a.len(), 16);
    }

    #[test]
    fn test_license_roundtrip() {
        // 用测试密钥对生成并验证注册码
        let signing_key = SigningKey::generate(&mut rand::rngs::OsRng);
        let verifying_key = signing_key.verifying_key();

        let machine_code = "ABCD1234EFGH5678";
        let expiry = 9999999999u64; // 远未来

        // 生成注册码
        let mut data = Vec::new();
        data.extend_from_slice(machine_code.as_bytes());
        data.extend_from_slice(format!("{:010}", expiry).as_bytes());
        let signature = signing_key.sign(&data);
        let mut full = data;
        full.extend_from_slice(&signature.to_bytes());
        let license = B64.encode(&full);

        // 直接用 verifying_key 验证签名逻辑
        let decoded = B64.decode(&license).unwrap();
        assert_eq!(decoded.len(), 90);
        let sig = Signature::from_bytes(decoded[26..90].try_into().unwrap());
        assert!(verifying_key.verify(&decoded[..26], &sig).is_ok());

        // 验证格式解析（机器码不匹配会失败，但格式应该正确）
        let result = verify_license(&license);
        // 机器码不匹配（除非测试机器码恰好是 ABCD1234EFGH5678）
        assert!(result.is_err());
        let err = result.unwrap_err().to_string();
        assert!(err.contains("机器码不匹配") || err.contains("注册码已过期"));
    }
}
