import { Routes } from '@angular/router';
import { LiveLogComponent } from './combat-log/live-log.component';
import { adminOnly } from './core/admin.guard';
import { DashboardPage } from './dashboard/dashboard.page';
import { PlaceholderPage } from './pages/placeholder.page';
import { RaiderPage } from './raider/raider.page';
import { ShellComponent } from './shell/shell.component';

export const routes: Routes = [
  {
    path: '',
    component: ShellComponent,
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      { path: 'dashboard', component: DashboardPage, data: { title: 'Dashboard' } },
      { path: 'bosses', component: PlaceholderPage, data: { title: 'Bosses' } },
      { path: 'mechanics', component: PlaceholderPage, data: { title: 'Mechanics' } },
      { path: 'defensives', component: PlaceholderPage, data: { title: 'Defensives' } },
      { path: 'raiders/:id', component: RaiderPage },
      { path: 'watcher', component: LiveLogComponent, canActivate: [adminOnly], data: { title: 'Watcher' } },
      { path: '**', redirectTo: 'dashboard' },
    ],
  },
];
