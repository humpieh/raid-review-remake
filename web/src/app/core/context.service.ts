import { Injectable, inject, signal } from '@angular/core';
import { ApiError, ApiService, toApiError } from './api';
import type { AppContext } from './context';

/**
 * The shell's context: the guild dropdown, the difficulty switch and the tiers. Loaded once when the shell
 * starts and again after a change, so every page sees the choice the visitor just made.
 */
@Injectable({ providedIn: 'root' })
export class ContextService {
  private readonly api = inject(ApiService);

  /** The last answer from GET /api/context, or null until it arrives. */
  readonly context = signal<AppContext | null>(null);
  readonly loading = signal(false);
  readonly error = signal<ApiError | null>(null);

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      this.context.set(await this.api.context());
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.loading.set(false);
    }
  }

  /** Show another guild from now on (the site keeps it in the visitor's session). */
  async selectGuild(id: string): Promise<void> {
    try {
      await this.api.selectGuild(id);
      await this.load();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  /** Show Heroic or Mythic from now on. */
  async setDifficulty(difficulty: number): Promise<void> {
    try {
      await this.api.setDifficulty(difficulty);
      await this.load();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }
}
