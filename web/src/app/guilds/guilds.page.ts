import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { ApiService, toApiError } from '../core/api';
import { ContextService } from '../core/context.service';
import type { GuildOption } from '../core/context';
import { GuideLinkComponent } from '../guides/guide-link.component';

/** Guilds: the tracked guilds and the shown guild's character renames. */
@Component({
  selector: 'app-guilds-page',
  templateUrl: './guilds.page.html',
  imports: [GuideLinkComponent],
  styleUrl: './guilds.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class GuildsPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  protected readonly context = inject(ContextService);

  protected readonly addUrl = signal('');
  protected readonly adding = signal(false);
  protected readonly renaming = signal<string | null>(null);
  protected readonly renameValue = signal('');
  protected readonly renames = signal<{ old_name: string; new_name: string }[]>([]);
  protected readonly renameOld = signal('');
  protected readonly renameNew = signal('');
  protected readonly error = signal<string | null>(null);
  protected readonly notice = signal<string | null>(null);

  ngOnInit(): void {
    void this.loadRenames();
  }

  protected async addGuild(): Promise<void> {
    const url = this.addUrl().trim();
    if (!url) {
      return;
    }
    this.adding.set(true);
    this.error.set(null);
    this.notice.set(null);
    try {
      const answer = await this.api.addGuild(url);
      this.addUrl.set('');
      this.notice.set(
        answer.new
          ? `Added ${answer.label}. Nothing is imported yet: pick its logs on the Ingest page.`
          : `${answer.label} is already tracked.`,
      );
      await this.context.load();
      await this.loadRenames();
      // A new guild has nothing imported yet (owner, 2026-12-24): its logs are picked on the Ingest page.
      void this.router.navigate(answer.new ? ['/ingest'] : ['/dashboard']);
    } catch (error) {
      this.error.set(toApiError(error).message);
    } finally {
      this.adding.set(false);
    }
  }

  protected startRename(guild: GuildOption): void {
    this.renaming.set(guild.id);
    this.renameValue.set(guild.label);
  }

  protected async saveRename(): Promise<void> {
    const id = this.renaming();
    if (!id) {
      return;
    }
    try {
      await this.api.setGuildLabel(this.renameValue());
      this.renaming.set(null);
      await this.context.load();
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
  }

  protected async selectGuild(guild: GuildOption): Promise<void> {
    await this.context.selectGuild(guild.id);
    await this.loadRenames();
  }

  protected async deleteGuild(guild: GuildOption): Promise<void> {
    if (!confirm(`Delete ${guild.label} and all its data? This cannot be undone.`)) {
      return;
    }
    try {
      const answer = await this.api.deleteGuild(guild.id);
      this.notice.set(answer.warning ?? `Deleted ${guild.label}.`);
      await this.context.load();
      await this.loadRenames();
      if (this.context.context()?.guild?.id === guild.id) {
        void this.router.navigate(['/dashboard']);
      }
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
  }

  protected async loadRenames(): Promise<void> {
    try {
      this.renames.set((await this.api.guildRenames()).renames);
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
  }

  protected async addRename(): Promise<void> {
    const oldName = this.renameOld().trim();
    const newName = this.renameNew().trim();
    if (!oldName || !newName) {
      return;
    }
    try {
      this.renames.set((await this.api.addGuildRename(oldName, newName)).renames);
      this.renameOld.set('');
      this.renameNew.set('');
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
  }

  protected async removeRename(oldName: string): Promise<void> {
    try {
      this.renames.set((await this.api.removeGuildRename(oldName)).renames);
    } catch (error) {
      this.error.set(toApiError(error).message);
    }
  }

  protected inputValue(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }
}
