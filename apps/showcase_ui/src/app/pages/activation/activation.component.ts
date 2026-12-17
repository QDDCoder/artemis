import { ChangeDetectorRef, Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { TauriService } from '../../services/tauri.service';

@Component({
  selector: 'app-activation',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './activation.component.html',
  styleUrl: './activation.component.scss',
})
export class ActivationComponent implements OnInit {
  machineCode = '';
  licenseCode = '';
  status = '';
  error = '';
  activating = false;
  activated = false;

  constructor(
    private tauri: TauriService,
    private router: Router,
    private cdr: ChangeDetectorRef,
  ) {}

  async ngOnInit() {
    try {
      this.machineCode = await this.tauri.getMachineCode();
      this.cdr.detectChanges();
      // 检查是否已激活
      const status = await this.tauri.getLicenseStatus();
      if (status.valid) {
        this.activated = true;
        this.status = status.message;
        this.cdr.detectChanges();
        setTimeout(() => this.router.navigate(['/']), 1500);
      }
    } catch (e) {
      this.machineCode = '获取失败';
      this.error = `无法连接桌面授权服务：${e}`;
      this.cdr.detectChanges();
    }
  }

  copyMachineCode() {
    navigator.clipboard.writeText(this.machineCode);
  }

  async activate() {
    if (!this.licenseCode.trim()) {
      this.error = '请输入注册码';
      this.cdr.detectChanges();
      return;
    }
    this.activating = true;
    this.error = '';
    this.cdr.detectChanges();
    try {
      const result = await this.tauri.activateLicense(this.licenseCode.trim());
      if (result.valid) {
        this.activated = true;
        this.status = '激活成功！正在进入主界面...';
        this.cdr.detectChanges();
        setTimeout(() => this.router.navigate(['/']), 1500);
      } else {
        this.error = result.message;
        this.cdr.detectChanges();
      }
    } catch (e: any) {
      this.error = e?.toString() || '激活失败';
      this.cdr.detectChanges();
    } finally {
      this.activating = false;
      this.cdr.detectChanges();
    }
  }
}
