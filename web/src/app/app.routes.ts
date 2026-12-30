import { Routes } from '@angular/router';
import { LiveLogComponent } from './combat-log/live-log.component';
import { adminOnly } from './core/admin.guard';
import { BossesPage } from './bosses/bosses.page';
import { DashboardPage } from './dashboard/dashboard.page';
import { GuildsPage } from './guilds/guilds.page';
import { IngestPage } from './ingest/ingest.page';
import { MechanicsPage } from './mechanics/mechanics.page';
import { OfficersPage } from './officers/officers.page';
import { RaiderPage } from './raider/raider.page';
import { RuleTesterPage } from './rule-tester/rule-tester.page';
import { ShellComponent } from './shell/shell.component';
import { TiersPage } from './tiers/tiers.page';
import { ToolsPage } from './tools/tools.page';

export const routes: Routes = [
  {
    path: '',
    component: ShellComponent,
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
      { path: 'dashboard', component: DashboardPage, data: { title: 'Dashboard' } },
      { path: 'ingest', component: IngestPage, data: { title: 'Ingest' } },
      { path: 'guilds', component: GuildsPage, data: { title: 'Guilds' } },
      { path: 'tiers', component: TiersPage, data: { title: 'Tiers' } },
      { path: 'bosses', component: BossesPage, data: { title: 'Bosses' } },
      { path: 'mechanics', component: MechanicsPage, data: { title: 'Mechanics' } },
      { path: 'defensives', component: ToolsPage, data: { title: 'Defensives' } },
      { path: 'officers', component: OfficersPage, canActivate: [adminOnly], data: { title: 'Officers' } },
      { path: 'raiders/:id', component: RaiderPage },
      { path: 'rule-tester', component: RuleTesterPage, canActivate: [adminOnly], data: { title: 'Rule tester' } },
      { path: 'watcher', component: LiveLogComponent, canActivate: [adminOnly], data: { title: 'Watcher' } },
      { path: '**', redirectTo: 'dashboard' },
    ],
  },
];
