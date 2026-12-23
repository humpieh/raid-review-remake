import { ChangeDetectionStrategy, Component, OnInit, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ApiService } from '../core/api';
import { ContextService } from '../core/context.service';

/**
 * The frame every page sits in: the sidebar with the guild dropdown, the difficulty switch and the page links
 * (the same pieces as the server-rendered pages' base.html), then the page itself.
 */
@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './shell.component.html',
  styleUrl: './shell.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ShellComponent implements OnInit {
  protected readonly context = inject(ContextService);
  protected readonly api = inject(ApiService);

  ngOnInit(): void {
    void this.context.load();
  }

  protected onGuild(event: Event): void {
    void this.context.selectGuild((event.target as HTMLSelectElement).value);
  }

  protected pickDifficulty(id: number): void {
    if (this.context.context()?.difficulty.current !== id) {
      void this.context.setDifficulty(id);
    }
  }
}
