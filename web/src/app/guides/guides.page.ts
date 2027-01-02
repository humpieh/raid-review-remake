import { ChangeDetectionStrategy, Component, computed, effect, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { map } from 'rxjs';
import ingestJson from './content/ingest.json';
import startJson from './content/start.json';
import topicsJson from './topics.json';
import {
  Guide,
  GuideBlock,
  GuideItem,
  GuideMarker,
  GuidePicture,
  GuideTopic,
  denserFile,
  readGuide,
} from './guides.model';

/** Every written guide by its id, read and checked once, here: a new guide is a file and one line. */
const GUIDES: Record<string, Guide> = { start: readGuide(startJson), ingest: readGuide(ingestJson) };

type PictureBlock = Extract<GuideBlock, { type: 'picture' }>;

/** What a picture shows at one of its circles: the explanation, and the circle's place. */
interface Tip {
  n: number;
  marker: GuideMarker;
  item: GuideItem;
}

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
  /** The circle and the explanation that are lit, as the picture's place and the number; null when none is. */
  protected readonly lit = signal<string | null>(null);
  /** The explanation shown at its circle: while the pointer rests on the circle, or the circle has the keyboard's focus. */
  protected readonly tip = signal<string | null>(null);
  /** The explanation a tap keeps at its circle, until a tap elsewhere: a touch screen has no pointer to rest. */
  protected readonly pinned = signal<string | null>(null);

  constructor() {
    // Another guide opened: nothing is lit or shown, and the page starts at its top.
    effect(() => {
      this.shown();
      this.lit.set(null);
      this.tip.set(null);
      this.pinned.set(null);
      window.scrollTo(0, 0);
    });
  }

  protected key(block: number, n: number): string {
    return `${block}:${n}`;
  }

  protected anchor(block: number, n: number): string {
    return `guide-${block}-${n}`;
  }

  /** The explanation of one of a picture's circles. */
  protected explanation(block: number, n: number): GuideItem | null {
    return this.pictureAt(block)?.items.find((item) => item.n === n) ?? null;
  }

  /** The explanation shown at a circle of this picture, with the circle's place; null while none is. */
  protected tipFor(block: number): Tip | null {
    const blockOf = this.pictureAt(block);
    const shown = this.tip();
    if (!blockOf || !shown) {
      return null;
    }
    for (const marker of blockOf.picture.markers) {
      const item = this.explanation(block, marker.n);
      if (item && shown === this.key(block, marker.n)) {
        return { n: marker.n, marker, item };
      }
    }
    return null;
  }

  /** Where the shown explanation stands: at its circle, as a share of the picture. */
  protected tipStyle(marker: GuideMarker): string {
    return `--x: ${marker.x}%; --y: ${marker.y}%`;
  }

  /** A picture and its copy with two pixels per page pixel: the browser takes the copy on a screen with dense pixels. */
  protected sources(picture: GuidePicture): string {
    const file = `guides/${this.guide()?.id}/${picture.file}`;
    return `${file} 1x, ${denserFile(file)} 2x`;
  }

  /** The pointer comes to rest on a circle, or the keyboard's focus does. */
  protected overMarker(block: number, n: number): void {
    this.lit.set(this.key(block, n));
    this.tip.set(this.key(block, n));
  }

  /** The pointer leaves a circle: what a tap kept stays, and nothing else. */
  protected leaveMarker(): void {
    this.lit.set(this.pinned());
    this.tip.set(this.pinned());
  }

  protected overItem(block: number, n: number): void {
    this.lit.set(this.key(block, n));
  }

  protected leaveItem(): void {
    this.lit.set(this.pinned());
  }

  /**
   * A circle was picked. A tap on a touch screen keeps its explanation at the circle until a tap elsewhere; a
   * click brings the explanation under the picture into view.
   */
  protected pick(event: MouseEvent, block: number, n: number): void {
    this.overMarker(block, n);
    const pointer = (event as PointerEvent).pointerType;
    if (pointer === 'touch' || pointer === 'pen') {
      this.pinned.set(this.key(block, n));
      return;
    }
    document.getElementById(this.anchor(block, n))?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }

  /** A tap elsewhere on the picture lets the kept explanation go. */
  protected untouch(event: MouseEvent): void {
    const target = event.target as Element | null;
    if (target?.closest('.rr-guide-marker')) {
      return;
    }
    this.pinned.set(null);
    this.lit.set(null);
    this.tip.set(null);
  }

  protected open(topic: GuideTopic): void {
    if (topic.written && topic.id !== this.shown()) {
      void this.router.navigate(['/guides', topic.id]);
    }
  }

  private pictureAt(block: number): PictureBlock | null {
    const found = this.guide()?.blocks[block];
    return found && found.type === 'picture' ? found : null;
  }
}
