import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, ParamMap, provideRouter } from '@angular/router';
import { Subject } from 'rxjs';
import { GuideLinkComponent } from './guide-link.component';
import { GuidesPage } from './guides.page';

/** The test DOM cannot scroll; the page asks the browser to when a mark is picked. */
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function (): void {};
}

/**
 * The Guides page (docs/guides.md): the guide the address names is shown from its file, every mark has its
 * explanation and lights it, what is not written says so, and the Guide button beside a page's title leads to
 * that page's guide. The guide files themselves are checked by tests/test_guides.py.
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
        marks: [...part.querySelectorAll<HTMLElement>('.rr-guide-marker')],
        items: [...part.querySelectorAll<HTMLElement>('.rr-guide-item')],
      }));
  }

  it('shows the Ingest guide: a capture for each numbered part but the steps', async () => {
    const { root } = await open('ingest');
    expect(root.querySelector('.rr-guide-title')?.textContent).toContain("Ingest: bringing the guild's logs");
    const tabs = [...root.querySelectorAll<HTMLButtonElement>('.rr-guide-tab')];
    expect(tabs.find((tab) => tab.getAttribute('aria-current') === 'page')?.textContent?.trim()).toBe('Ingest');
    expect(tabs.filter((tab) => tab.disabled).length).toBe(tabs.length - 1);
    const shots = [...root.querySelectorAll<HTMLElement>('.rr-guide-shot')];
    expect(shots.length).toBe(7);
    const sources = shots.map((shot) => shot.querySelector('img')?.getAttribute('src') ?? '');
    expect(sources.every((src) => /^guides\/ingest\/\d\d-[a-z-]+\.webp$/.test(src))).toBe(true);
    expect(sources[0]).toBe('guides/ingest/01-the-page-as-it-opens.webp');
    expect(shots.map((shot) => shot.querySelectorAll('.rr-guide-marker').length)).toEqual([17, 11, 4, 3, 4, 2, 3]);
    expect(root.querySelectorAll('.rr-guide-steps li').length).toBe(6);
    expect(root.querySelector('.rr-guide-quote p')?.textContent).toContain('Are you sure?');
  });

  it('gives every mark the number of its explanation, 1, 2, 3, and every explanation a name of its own', async () => {
    const { root } = await open('ingest');
    const parts = pictures(root);
    expect(parts.length).toBe(7);
    const ids = parts.flatMap((picture) => picture.items.map((item) => item.id));
    expect(ids.every(Boolean)).toBe(true);
    expect(new Set(ids).size).toBe(ids.length);
    for (const { marks, items } of parts) {
      const numbersOfMarks = marks.map((mark) => Number(mark.textContent?.trim()));
      expect(numbersOfMarks).toEqual(numbersOfMarks.map((_, at) => at + 1));
      expect(numbers(rootFor(items), '.rr-guide-item .rr-guide-n')).toEqual(numbersOfMarks);
      expect(items.every((item) => item.querySelector('h4') && item.querySelector('p'))).toBe(true);
    }
  });

  it('lights the explanation of the mark the pointer rests on or picks, in that picture only', async () => {
    const { fixture, root } = await open('ingest');
    const [first, , , fourth] = pictures(root);
    const mark = first.marks[14];
    const item = first.items[14];
    mark.dispatchEvent(new MouseEvent('mouseenter'));
    await fixture.whenStable();
    fixture.detectChanges();
    expect(item.classList.contains('rr-guide-item--lit')).toBe(true);
    expect(root.querySelectorAll('.rr-guide-item--lit').length).toBe(1);
    expect(root.querySelector('.rr-guide-marker--lit')).toBe(mark);
    mark.dispatchEvent(new MouseEvent('mouseleave'));
    await fixture.whenStable();
    fixture.detectChanges();
    expect(root.querySelector('.rr-guide-item--lit')).toBeNull();
    mark.click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(item.classList.contains('rr-guide-item--lit')).toBe(true);
    expect(item.querySelector('h4')?.textContent).toBe('Failed, with its reason');
    // the same number in another picture lights that picture's explanation, not the first picture's
    const markThere = fourth.marks[2];
    markThere.dispatchEvent(new MouseEvent('mouseenter'));
    await fixture.whenStable();
    fixture.detectChanges();
    const lit = [...root.querySelectorAll<HTMLElement>('.rr-guide-item--lit')];
    expect(lit).toEqual([fourth.items[2]]);
    expect(lit[0].querySelector('h4')?.textContent).toBe('The cross');
  });

  it('says of a guide that is not written that it is not, and links the ones that are', async () => {
    const { root } = await open('dashboard');
    expect(root.querySelector('.rr-guide-missing h2')?.textContent).toContain('not written yet');
    expect(root.querySelector('.rr-guide-title')).toBeNull();
    expect([...root.querySelectorAll('.rr-guide-missing a')].map((link) => link.getAttribute('href'))).toEqual([
      '/guides/ingest',
    ]);
  });

  it('follows the address to another guide', async () => {
    const { fixture, root } = await open('dashboard');
    address.next(convertToParamMap({ topic: 'ingest' }));
    await fixture.whenStable();
    fixture.detectChanges();
    expect(root.querySelector('.rr-guide-title')?.textContent).toContain('Ingest: bringing');
    expect(root.querySelector('.rr-guide-missing')).toBeNull();
  });

  /** The element the explanations hang under: the list of the picture they belong to. */
  function rootFor(items: HTMLElement[]): HTMLElement {
    return items[0].closest('ol') as HTMLElement;
  }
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
