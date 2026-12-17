import { Injectable } from '@angular/core';
import { invoke } from '@tauri-apps/api/core';

export interface LicenseStatus {
  valid: boolean;
  machine_code: string;
  expiry: number | null;
  message: string;
}

@Injectable({ providedIn: 'root' })
export class TauriService {
  /** 是否运行在 Tauri 桌面端（非浏览器） */
  get isDesktop(): boolean {
    return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window;
  }

  /** 获取本机机器码 */
  async getMachineCode(): Promise<string> {
    if (!this.isDesktop) return 'BROWSER-MODE';
    return invoke<string>('cmd_get_machine_code');
  }

  /** 获取注册码状态 */
  async getLicenseStatus(): Promise<LicenseStatus> {
    if (!this.isDesktop) {
      return { valid: true, machine_code: 'BROWSER-MODE', expiry: null, message: '浏览器模式' };
    }
    return invoke<LicenseStatus>('cmd_get_license_status');
  }

  /** 激活注册码 */
  async activateLicense(code: string): Promise<LicenseStatus> {
    return invoke<LicenseStatus>('cmd_activate_license', { code });
  }
}
