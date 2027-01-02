import { Routes } from '@angular/router';
import { adminOnly } from './core/admin.guard';
import { BossesPage } from './bosses/bosses.page';
import { DashboardPage } from './dashboard/dashboard.page';
import { GuildsPage } from './guilds/guilds.page';
import { IngestPage } from './ingest/ingest.page';
import { MechanicsPage } from './mechanics/mechanics.page';
import { RaiderPage } from './raider/raider.page';
import { ShellComponent } from './shell/shell.component';
import { TiersPage } from './tiers/tiers.page';
import { ToolsPage } from './tools/tools.page';
import topicsJson from './guides/topics.json';

/** Where the Guides link goes: the first guide that is written ("Start here" once it is, Ingest until then). */
const FIRST_GUIDE = (topicsJson.find((topic) => topic.written) ?? topicsJson[0]).id;

/**
 * The pages every officer opens load with the app. The admin-only pages and the guides load when they are opened
 * (guides/guides.page.ts): an officer who never opens them never downloads them, and the first load is smaller
 * than it was with the three admin pages in it. The admin check runs before a page is loaded.
 */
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
      {
        path: 'officers',
        canActivate: [adminOnly],
        data: { title: 'Officers' },
        loadComponent: () => import('./officers/officers.page').then((m) => m.OfficersPage),
      },
      { path: 'raiders/:id', component: RaiderPage },
      {
        path: 'rule-tester',
        canActivate: [adminOnly],
        data: { title: 'Rule tester' },
        loadComponent: () => import('./rule-tester/rule-tester.page').then((m) => m.RuleTesterPage),
      },
      {
        path: 'watcher',
        canActivate: [adminOnly],
        data: { title: 'Watcher' },
        loadComponent: () => import('./combat-log/live-log.component').then((m) => m.LiveLogComponent),
      },
      { path: 'guides', pathMatch: 'full', redirectTo: `guides/${FIRST_GUIDE}` },
      {
        path: 'guides/:topic',
        data: { title: 'Guides' },
        loadComponent: () => import('./guides/guides.page').then((m) => m.GuidesPage),
      },
      { path: '**', redirectTo: 'dashboard' },
    ],
  },
];
