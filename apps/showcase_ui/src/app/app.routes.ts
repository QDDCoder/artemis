import { Routes } from '@angular/router';
import { HomeComponent } from './pages/home/home.component';
import { WorkspaceComponent } from './pages/workspace/workspace.component';
import { LegacyWorkspaceComponent } from './pages/legacy-workspace/legacy-workspace.component';
import { AutomationsComponent } from './pages/automations/automations.component';
import { NotificationsComponent } from './pages/notifications/notifications.component';
import { ActivationComponent } from './pages/activation/activation.component';
import { licenseGuard } from './guards/license.guard';

export const routes: Routes = [
  { path: 'activate', component: ActivationComponent },
  { path: '', component: HomeComponent, canActivate: [licenseGuard] },
  { path: 'workspace', component: WorkspaceComponent, canActivate: [licenseGuard] },
  { path: 'automations', component: AutomationsComponent, canActivate: [licenseGuard] },
  { path: 'notifications', component: NotificationsComponent, canActivate: [licenseGuard] },
  { path: 'check', component: LegacyWorkspaceComponent, canActivate: [licenseGuard] },
  { path: '**', redirectTo: '' }
];
