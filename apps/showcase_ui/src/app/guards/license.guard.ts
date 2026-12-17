import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { TauriService } from '../services/tauri.service';

export const licenseGuard: CanActivateFn = async () => {
  const tauri = inject(TauriService);
  const router = inject(Router);

  // 浏览器模式不检查
  if (!tauri.isDesktop) return true;

  try {
    const status = await tauri.getLicenseStatus();
    if (status.valid) return true;
    router.navigate(['/activate']);
    return false;
  } catch {
    router.navigate(['/activate']);
    return false;
  }
};
