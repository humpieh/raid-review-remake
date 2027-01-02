import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { ApiService, toApiError } from '../core/api';
import { ContextService } from '../core/context.service';
import { GuideLinkComponent } from '../guides/guide-link.component';

/** Tiers: created automatically per Warcraft Logs zone; one is what every page shows by default. */
@Component({
  selector: 'app-tiers-page',
  templateUrl: './tiers.page.html',
  imports: [GuideLinkComponent],
  styleUrl: './tiers.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TiersPage {
  private readonly api = inject(ApiService);
  protected readonly context = inject(ContextService);
  protected readonly saving = signal<number | null>(null);
  protected readonly error = signal<string | null>(null);

  protected readonly tiers = computed(() => this.context.context()?.tiers ?? []);

  protected async setCurrent(tierId: number): Promise<void> {
    this.saving.set(tierId);
    this.error.set(null);
    try {
      await this.api.setCurrentTier(tierId);
      await this.context.load();
    } catch (error) {
      this.error.set(toApiError(error).message);
    } finally {
      this.saving.set(null);
    }
  }
}
