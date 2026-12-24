import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { DOCUMENT } from '@angular/common';
import { ContextService } from '../core/context.service';
import { collectPage, copyText, stockholmStamp, toDiscord, toMarkdown, type CopyFormat } from '../shared/copy-page';

/**
 * "Copy page", in the sidebar (the plan's Phase 4): copies what the page shows as tables for the officers'
 * channel. One button gives text for Discord, the small link next to it Markdown; both follow the filters, the
 * sort and the boss cards that are open, since they read the page as it stands.
 */
@Component({
  selector: 'app-copy-page',
  template: `
    <div class="rr-copypage">
      <button
        type="button"
        class="rr-btn rr-btn--ghost rr-copypage-btn"
        title="Copy what this page shows as tables, for the officers' channel (text for Discord)"
        (click)="copy('discord')"
      >
        ⧉ Copy page
      </button>
      <button
        type="button"
        class="rr-link-button rr-copypage-markdown"
        title="Copy the page's tables as Markdown"
        (click)="copy('markdown')"
      >
        Markdown
      </button>
      <span class="rr-copypage-status" aria-live="polite">{{ status() }}</span>
    </div>
  `,
  styleUrl: './copy-page.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class CopyPageComponent {
  private readonly context = inject(ContextService);
  private readonly document = inject(DOCUMENT);
  protected readonly status = signal('');
  private statusTimer: ReturnType<typeof setTimeout> | null = null;

  protected async copy(format: CopyFormat): Promise<void> {
    const page = collectPage(this.document.querySelector('.rr-content'));
    if (!page.tables.length && !page.stats.length) {
      this.say('Nothing to copy on this page.');
      return;
    }
    const context = this.context.context();
    const text =
      format === 'discord'
        ? toDiscord(page, { guild: context?.guild?.label ?? null, difficulty: context?.difficulty.name ?? null, when: stockholmStamp(new Date()) })
        : toMarkdown(page, { guild: context?.guild?.label ?? null, difficulty: context?.difficulty.name ?? null, when: stockholmStamp(new Date()) });
    try {
      await copyText(text, this.document);
      const tables = page.tables.length;
      const what = tables ? `${tables} table${tables === 1 ? '' : 's'}` : 'the figures above the table';
      // Discord takes 2,000 characters a message: say so when a copy for it runs past that.
      const long = format === 'discord' && text.length > 2000 ? ', more than Discord takes in one message (2,000)' : '';
      this.say(`Copied ${format === 'discord' ? 'for Discord' : 'as Markdown'}: ${what}, ${text.length.toLocaleString('en-GB')} characters${long}.`);
    } catch {
      this.say('The browser refused to copy. Select the table and copy it by hand.');
    }
  }

  private say(text: string): void {
    if (this.statusTimer) {
      clearTimeout(this.statusTimer);
    }
    this.status.set(text);
    this.statusTimer = setTimeout(() => this.status.set(''), 6000);
  }
}
