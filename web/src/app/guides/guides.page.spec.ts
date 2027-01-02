import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, ParamMap, provideRouter } from '@angular/router';
import { Subject } from 'rxjs';
import { GuideLinkComponent } from './guide-link.component';
import { GuidesPage } from './guides.page';

/** The test DOM cannot scroll; the page asks the browser to when a circle is clicked. */
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function (): void {};
}

/** What the browser tells an element: the pointer came or left, was clicked, or the keyboard's focus came or left. */
function fire(element: Element, type: string, pointerType?: string): void {
  const event = new MouseEvent(type, { bubbles: true });
  if (pointerType) {
    Object.defineProperty(event, 'pointerType', { value: pointerType });
  }
  element.dispatchEvent(event);
}

/**
 * The Guides page (docs/guides.md): the guide the address names is shown from its file, every mark has its
 * explanation, shows it at the mark and lights it, what is not written says so, and the Guide button beside a
 * page's title leads to that page's guide. The guide files themselves are checked by tests/test_guides.py.
 */
describe('the Guides page', () => {
  const address = new Subject<ParamMap>();

  /** The page opened on guides/<topic>. */
  async function open(topic: string) {
    await TestBed.configureTestingModule({
      imports: [GuidesPage],
      providers: [
        provideRouter([{ path: 'guides/:topic', component: GuidesPage }]),
        { provide: ActivatedRoute, useValue: { paramMap: address } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(GuidesPage);
    address.next(convertToParamMap({ topic }));
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, root: fixture.nativeElement as HTMLElement };
  }

  async function settle(fixture: { whenStable: () => Promise<boolean>; detectChanges: () => void }) {
    await fixture.whenStable();
    fixture.detectChanges();
  }

  /** What the elements matching the selector say, as numbers. */
  function numbers(root: HTMLElement, selector: string): number[] {
    return [...root.querySelectorAll(selector)].map((el) => Number(el.textContent?.trim()));
  }

  /** The parts with a picture, in order; each with its marks (the n-th is the n-th button) and its explanations. */
  function pictures(root: HTMLElement) {
    return [...root.querySelectorAll<HTMLElement>('.rr-guide-part')]
      .filter((part) => part.querySelector('.rr-guide-shot'))
      .map((part) => ({
        part,
        shot: part.querySelector<HTMLElement>('.rr-guide-shot') as HTMLElement,
        marks: [...part.querySelectorAll<HTMLElement>('.rr-guide-marker')],
        items: [...part.querySelectorAll<HTMLElement>('.rr-guide-item')],
      }));
  }

  it('shows the Ingest guide: a capture for each numbered part but the steps', async () => {
    const { root } = await open('ingest');
    expect(root.querySelector('.rr-guide-title')?.textContent).toContain("Ingest: bringing the guild's logs");
    const tabs = [...root.querySelectorAll<HTMLButtonElement>('.rr-guide-tab')];
    expect(tabs.find((tab) => tab.getAttribute('aria-current') === 'page')?.textContent?.trim()).toBe('Ingest');
    expect(tabs.filter((tab) => tab.disabled).length).toBe(tabs.length - 2);
    const shots = [...root.querySelectorAll<HTMLElement>('.rr-guide-shot')];
    expect(shots.length).toBe(7);
    // a picture is never shown wider than its own size, which is within the reading width: no screen has to shrink it
    expect(shots.map((shot) => shot.style.maxWidth)).toEqual(['1600px', '1600px', '1600px', '500px', '1579px', '1600px', '1579px']);
    // and the browser takes the copy with two pixels per page pixel on a screen with dense pixels
    const sets = [...root.querySelectorAll<HTMLImageElement>('.rr-guide-shot img')].map((image) => image.getAttribute('srcset'));
    expect(sets[0]).toBe('guides/ingest/01-the-page-as-it-opens.webp 1x, guides/ingest/01-the-page-as-it-opens@2x.webp 2x');
    expect(sets.every((set) => /^(guides\/ingest\/.+)\.webp 1x, \1@2x\.webp 2x$/.test(set ?? ''))).toBe(true);
    const sources = shots.map((shot) => shot.querySelector('img')?.getAttribute('src') ?? '');
    expect(sources.every((src) => /^guides\/ingest\/\d\d-[a-z-]+\.webp$/.test(src))).toBe(true);
    expect(sources[0]).toBe('guides/ingest/01-the-page-as-it-opens.webp');
    expect(shots.map((shot) => shot.querySelectorAll('.rr-guide-marker').length)).toEqual([17, 11, 4, 3, 4, 2, 3]);
    expect(root.querySelectorAll('.rr-guide-steps li').length).toBe(6);
    expect(root.querySelector('.rr-guide-quote p')?.textContent).toContain('Are you sure?');
  });

  it("shows the Start here guide: the menu on the left and the site's words, in five captures", async () => {
    const { root } = await open('start');
    expect(root.querySelector('.rr-guide-title')?.textContent).toContain('Start here: the menu on the left');
    const tabs = [...root.querySelectorAll<HTMLButtonElement>('.rr-guide-tab')];
    expect(tabs.find((tab) => tab.getAttribute('aria-current') === 'page')?.textContent?.trim()).toBe('Start here');
    expect(tabs.filter((tab) => tab.disabled).length).toBe(tabs.length - 2);
    const shots = [...root.querySelectorAll<HTMLElement>('.rr-guide-shot')];
    expect(shots.map((shot) => shot.style.maxWidth)).toEqual(['1600px', '534px', '534px', '534px', '1299px']);
    expect(shots.map((shot) => shot.querySelector('img')?.getAttribute('src'))).toEqual([
      'guides/start/01-the-site-as-it-opens.webp',
      'guides/start/02-the-menu-upper-part.webp',
      'guides/start/03-the-menu-data-and-help.webp',
      'guides/start/04-the-bottom-of-the-menu.webp',
      'guides/start/05-the-filters-above-a-page.webp',
    ]);
    expect(shots.map((shot) => shot.querySelectorAll('.rr-guide-marker').length)).toEqual([9, 8, 6, 3, 4]);
    // the circles of the first picture are numbered from the top down, as the eye reads
    expect(shots[0].querySelector('.rr-guide-marker')?.getAttribute('aria-label')).toBe('Explanation 1: Guide');
    expect(shots[0].querySelectorAll('.rr-guide-marker')[8].getAttribute('aria-label')).toBe('Explanation 9: Your account');
    // the site's own words, as a list of terms
    expect([...root.querySelectorAll('.rr-guide-notes dt')].map((term) => term.textContent?.trim())).toEqual([
      'Raid night',
      'Tier',
      'Imported, Update, Failed',
      'Points',
      'LIVE and Auto',
    ]);
    expect(root.querySelector('.rr-guide-steps')).toBeNull();
    expect(root.querySelector('.rr-guide-quote')).toBeNull();
  });

  it('gives every mark the number of its explanation, 1, 2, 3, and every explanation a name of its own', async () => {
    const { root } = await open('ingest');
    const parts = pictures(root);
    expect(parts.length).toBe(7);
    const ids = parts.flatMap((picture) => picture.items.map((item) => item.id));
    expect(ids.every(Boolean)).toBe(true);
    expect(new Set(ids).size).toBe(ids.length);
    for (const { items } of parts) {
      const list = items[0].closest('ol') as HTMLElement;
      const numbersOfMarks = numbers(list.closest('.rr-guide-part') as HTMLElement, '.rr-guide-marker');
      expect(numbersOfMarks).toEqual(numbersOfMarks.map((_, at) => at + 1));
      expect(numbers(list, '.rr-guide-item .rr-guide-n')).toEqual(numbersOfMarks);
      expect(items.every((item) => item.querySelector('h4') && item.querySelector('p'))).toBe(true);
    }
  });

  it('lights the explanation of the mark the pointer rests on or picks, in that picture only', async () => {
    const { fixture, root } = await open('ingest');
    const [first, , , fourth] = pictures(root);
    const mark = first.marks[14];
    const item = first.items[14];
    fire(mark, 'mouseenter');
    await settle(fixture);
    expect(item.classList.contains('rr-guide-item--lit')).toBe(true);
    expect(root.querySelectorAll('.rr-guide-item--lit').length).toBe(1);
    expect(root.querySelector('.rr-guide-marker--lit')).toBe(mark);
    fire(mark, 'mouseleave');
    await settle(fixture);
    expect(root.querySelector('.rr-guide-item--lit')).toBeNull();
    mark.click();
    await settle(fixture);
    expect(item.classList.contains('rr-guide-item--lit')).toBe(true);
    expect(item.querySelector('h4')?.textContent).toBe('Failed, with its reason');
    // the same number in another picture lights that picture's explanation, not the first picture's
    const markThere = fourth.marks[2];
    fire(markThere, 'mouseenter');
    await settle(fixture);
    const lit = [...root.querySelectorAll<HTMLElement>('.rr-guide-item--lit')];
    expect(lit).toEqual([fourth.items[2]]);
    expect(lit[0].querySelector('h4')?.textContent).toBe('The cross');
  });

  it("shows a circle's explanation at the circle while the pointer rests on it, over the circle in the lower part", async () => {
    const { fixture, root } = await open('ingest');
    const [first] = pictures(root);
    expect(root.querySelector('.rr-guide-tip')).toBeNull();
    fire(first.marks[14], 'mouseenter');
    await settle(fixture);
    const tip = first.shot.querySelector<HTMLElement>('.rr-guide-tip');
    expect(root.querySelectorAll('.rr-guide-tip').length).toBe(1);
    expect(tip?.querySelector('h4')?.textContent).toBe('Failed, with its reason');
    expect(tip?.querySelector('p')?.textContent).toContain('The log could not be imported.');
    expect(tip?.getAttribute('style')).toBe('--x: 73.7%; --y: 79.2%;');
    expect(tip?.classList.contains('rr-guide-tip--above')).toBe(true);
    expect(tip?.getAttribute('role')).toBe('tooltip');
    expect(first.marks[14].getAttribute('aria-describedby')).toBe(tip?.id);
    expect(first.marks[14].getAttribute('aria-label')).toBe('Explanation 15: Failed, with its reason');
    fire(first.marks[14], 'mouseleave');
    await settle(fixture);
    expect(root.querySelector('.rr-guide-tip')).toBeNull();
  });

  it("shows the explanation of a circle in the upper part of a picture under the circle", async () => {
    const { fixture, root } = await open('ingest');
    const [first] = pictures(root);
    fire(first.marks[1], 'mouseenter');
    await settle(fixture);
    const tip = first.shot.querySelector<HTMLElement>('.rr-guide-tip');
    expect(tip?.getAttribute('style')).toBe('--x: 32.6%; --y: 5%;');
    expect(tip?.classList.contains('rr-guide-tip--above')).toBe(false);
    expect(tip?.querySelector('h4')?.textContent).toBe('Guide');
    expect(tip?.querySelector('p')?.textContent).toBe('Opens this guide.');
  });

  it('keeps the explanation at the circle after a tap, until a tap elsewhere on the picture', async () => {
    const { fixture, root } = await open('ingest');
    const [first] = pictures(root);
    const mark = first.marks[2];
    fire(mark, 'mouseenter');
    fire(mark, 'click', 'touch');
    await settle(fixture);
    expect(first.shot.querySelector('.rr-guide-tip h4')?.textContent).toBe('Warcraft Logs points');
    fire(mark, 'mouseleave');
    await settle(fixture);
    expect(first.shot.querySelector('.rr-guide-tip h4')?.textContent).toBe('Warcraft Logs points');
    expect(first.items[2].classList.contains('rr-guide-item--lit')).toBe(true);
    fire(first.shot.querySelector('.rr-guide-shot-frame') as HTMLElement, 'click', 'touch');
    await settle(fixture);
    expect(root.querySelector('.rr-guide-tip')).toBeNull();
    expect(root.querySelector('.rr-guide-item--lit')).toBeNull();
  });

  it('lets a click go on showing nothing at the circle once the pointer has left', async () => {
    const { fixture, root } = await open('ingest');
    const [first] = pictures(root);
    const mark = first.marks[2];
    fire(mark, 'mouseenter');
    mark.click();
    await settle(fixture);
    expect(first.shot.querySelector('.rr-guide-tip h4')?.textContent).toBe('Warcraft Logs points');
    fire(mark, 'mouseleave');
    await settle(fixture);
    expect(root.querySelector('.rr-guide-tip')).toBeNull();
  });

  it("shows nothing at a circle while the pointer rests on an explanation under the picture", async () => {
    const { fixture, root } = await open('ingest');
    const [first] = pictures(root);
    fire(first.items[0], 'mouseenter');
    await settle(fixture);
    expect(first.items[0].classList.contains('rr-guide-item--lit')).toBe(true);
    expect(root.querySelector('.rr-guide-tip')).toBeNull();
  });

  it("shows the explanation while the circle has the keyboard's focus", async () => {
    const { fixture, root } = await open('ingest');
    const [first] = pictures(root);
    fire(first.marks[0], 'focusin');
    await settle(fixture);
    expect(first.shot.querySelector('.rr-guide-tip h4')?.textContent).toBe('Ingest, in the menu');
    expect(first.items[0].classList.contains('rr-guide-item--lit')).toBe(true);
    fire(first.marks[0], 'focusout');
    await settle(fixture);
    expect(root.querySelector('.rr-guide-tip')).toBeNull();
    expect(root.querySelector('.rr-guide-item--lit')).toBeNull();
  });

  it('says of a guide that is not written that it is not, and links the ones that are', async () => {
    const { root } = await open('dashboard');
    expect(root.querySelector('.rr-guide-missing h2')?.textContent).toContain('not written yet');
    expect(root.querySelector('.rr-guide-title')).toBeNull();
    expect([...root.querySelectorAll('.rr-guide-missing a')].map((link) => link.getAttribute('href'))).toEqual([
      '/guides/start',
      '/guides/ingest',
    ]);
  });

  it('follows the address to another guide', async () => {
    const { fixture, root } = await open('dashboard');
    address.next(convertToParamMap({ topic: 'ingest' }));
    await settle(fixture);
    expect(root.querySelector('.rr-guide-title')?.textContent).toContain('Ingest: bringing');
    expect(root.querySelector('.rr-guide-missing')).toBeNull();
  });
});

describe('the Guide button beside a page title', () => {
  it('leads to its page\'s guide', async () => {
    await TestBed.configureTestingModule({ imports: [GuideLinkComponent], providers: [provideRouter([])] }).compileComponents();
    const fixture = TestBed.createComponent(GuideLinkComponent);
    fixture.componentRef.setInput('topic', 'ingest');
    await fixture.whenStable();
    fixture.detectChanges();
    const link = fixture.nativeElement.querySelector('a') as HTMLAnchorElement;
    expect(link.getAttribute('href')).toBe('/guides/ingest');
    expect(link.textContent?.trim()).toBe('Guide');
    expect(link.getAttribute('title')).toBe('A guide to this page');
  });
});
