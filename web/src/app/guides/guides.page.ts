import { ChangeDetectionStrategy, Component, computed, effect, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { map } from 'rxjs';
import ingestJson from './content/ingest.json';
import topicsJson from './topics.json';
import { Guide, GuideTopic, readGuide } from './guides.model';

/** Every written guide by its id, read and checked once, here: a new guide is a file and one line. */
const GUIDES: Record<string, Guide> = { ingest: readGuide(ingestJson) };

/**
 * Guides: how to use the site, one tab per page (docs/guides.md). The page is loaded only when it is opened, and
 * so are its pictures: nothing of it is in the app's first load.
 */
@Component({
  selector: 'app-guides-page',
  imports: [RouterLink],
  templateUrl: './guides.page.html',
  styleUrl: './guides.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class GuidesPage {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  protected readonly topics: GuideTopic[] = topicsJson;
  /** The guide the address names, guides/<id>. */
  protected readonly shown = toSignal(this.route.paramMap.pipe(map((params) => params.get('topic') ?? '')), {
    initialValue: '',
  });
  protected readonly guide = computed<Guide | null>(() => {
    const topic = this.topics.find((entry) => entry.id === this.shown());
    return topic?.written ? GUIDES[topic.id] ?? null : null;
  });
  protected readonly written = computed(() => this.topics.filter((topic) => topic.written));
  /** The marker and the explanation that are lit, as the block's place and the number; null when none is. */
  protected readonly lit = signal<string | null>(null);

  constructor() {
    // Another guide opened: nothing is lit, and the page starts at its top.
    effect(() => {
      this.shown();
      this.lit.set(null);
      window.scrollTo(0, 0);
    });
  }

  protected key(block: number, n: number): string {
    return `${block}:${n}`;
  }

  protected anchor(block: number, n: number): string {
    return `guide-${block}-${n}`;
  }

  /** The pointer rests on a marker or on its explanation (`block` is null when it left): both are lit. */
  protected light(block: number | null, n = 0): void {
    this.lit.set(block === null ? null : this.key(block, n));
  }

  /** A marker was picked: its explanation is lit and brought into view. */
  protected jump(block: number, n: number): void {
    this.lit.set(this.key(block, n));
    document.getElementById(this.anchor(block, n))?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  protected open(topic: GuideTopic): void {
    if (topic.written && topic.id !== this.shown()) {
      void this.router.navigate(['/guides', topic.id]);
    }
  }
}
