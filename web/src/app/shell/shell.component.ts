import { ChangeDetectionStrategy, Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { DOCUMENT } from '@angular/common';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map } from 'rxjs';
import { ApiService } from '../core/api';
import { ContextService } from '../core/context.service';
import { ImportQueueService, clockText, waitingForWarcraftLogs } from '../core/import-queue.service';
import { ThemeService } from '../core/theme.service';
import { CopyPageComponent } from './copy-page.component';

/**
 * The frame every page sits in: the sidebar with the guild dropdown, the difficulty switch and the page links
 * (the same pieces as the server-rendered pages' base.html), then the page itself. On narrow screens the
 * sidebar becomes a drawer behind the mobile top bar; the theme switch sits at the bottom of the sidebar.
 * The import queue shows live under the Ingest link, and this shell is what starts the work on it.
 */
@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, CopyPageComponent],
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ShellComponent implements OnInit {
  protected readonly context = inject(ContextService);
  protected readonly api = inject(ApiService);
  protected readonly theme = inject(ThemeService);
  protected readonly imports = inject(ImportQueueService);
  protected readonly menuOpen = signal(false);

  /** Warcraft Logs said to wait, and that time isn't up yet: nothing is imported before it. */
  protected readonly waitingNow = computed(() => waitingForWarcraftLogs(this.imports.waitingForWcl()));
  /** The run's progress bar under the Ingest link, 0 to 100. */
  protected readonly progress = computed(() => {
    const total = this.imports.total();
    return total ? Math.round((this.imports.settled() / total) * 100) : 0;
  });
  protected readonly clockText = clockText;

  /** A run of imports changes the pull counts on the difficulty buttons: they are loaded again when one ends. */
  private readonly reloadCounts = effect(() => {
    if (this.imports.finished()) {
      void this.context.load();
    }
  });

  private readonly router = inject(Router);
  private readonly document = inject(DOCUMENT);

  /** The Dashboard link is lit on a raider's page too, as it is on the server-rendered pages. */
  protected readonly onDashboard = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map(() => {
        const path = this.router.url.split('?')[0].replace(/\/$/, '');
        return path === '/dashboard' || path.startsWith('/raiders/');
      }),
    ),
    { initialValue: false },
  );

  ngOnInit(): void {
    void this.context.load();
    // Works on the import queue from every page, as the server-rendered pages' polls did, and shows it under
    // the Ingest link.
    this.imports.start();
  }

  protected async onGuild(event: Event): Promise<void> {
    const id = (event.target as HTMLSelectElement).value;
    await this.context.selectGuild(id);
    if (this.context.context()?.guild?.id === id) this.reloadPage();
  }

  protected async pickDifficulty(id: number): Promise<void> {
    if (this.context.context()?.difficulty.current === id) {
      return;
    }
    await this.context.setDifficulty(id);
    if (this.context.context()?.difficulty.current === id) this.reloadPage();
  }

  /**
   * The page is loaded again with the guild or difficulty just picked. Every page loads its data once, so
   * without this the old choice's numbers would stay on screen until another page was opened; the
   * server-rendered pages load again after a switch too (app/static/guilds.js). The address keeps the page
   * and its filters. A raider's page shows a raider of the guild shown before, so the Dashboard opens there.
   */
  protected reloadPage(): void {
    const load = () => this.document.defaultView?.location.reload();
    if (this.router.url.split('?')[0].startsWith('/raiders/')) {
      void this.router.navigateByUrl('/dashboard').then(load, load);
    } else {
      load();
    }
  }

  protected toggleMenu(): void {
    this.menuOpen.update((open) => !open);
  }

  protected closeMenu(): void {
    this.menuOpen.set(false);
  }
}
