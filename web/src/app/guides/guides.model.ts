/**
 * What the Guides page shows (docs/guides.md). One guide per page of the site: plain text and real captures of
 * the app with numbered marks. Every text is plain: the app inserts no HTML.
 */

/** A numbered mark on a picture, as a share of its width and height (0 to 100). */
export interface GuideMarker {
  n: number;
  x: number;
  y: number;
}

export interface GuidePicture {
  /** The file's name under web/public/guides/<guide>/, served from /guides/<guide>/. */
  file: string;
  alt: string;
  /** The picture's own size in px. Its width is within the reading width (docs/guides.md), so that a browser never
   * has to shrink it: a browser softens whatever it shrinks. */
  width: number;
  height: number;
  caption: string;
  markers: GuideMarker[];
}

/** The same picture with two pixels per page pixel, for a screen with dense pixels: the guide's srcset names both. */
export function denserFile(file: string): string {
  return file.replace(/(\.[A-Za-z0-9]+)$/, '@2x$1');
}

/** One numbered explanation under a picture. */
export interface GuideItem {
  n: number;
  title: string;
  text: string;
}

export type GuideBlock =
  | { type: 'paragraph'; text: string }
  | { type: 'picture'; heading?: string; picture: GuidePicture; items: GuideItem[] }
  | { type: 'steps'; heading: string; steps: string[] }
  | { type: 'notes'; heading: string; intro?: string; notes: { title: string; text: string }[] }
  /** Words the site or the browser says, shown as a quotation. */
  | { type: 'quote'; heading?: string; text: string; after?: string };

export interface Guide {
  id: string;
  /** The guide's own heading. */
  title: string;
  intro: string;
  blocks: GuideBlock[];
}

/** One tab of the Guides page: a guide that is written, or one that is promised. */
export interface GuideTopic {
  id: string;
  /** What the tab says. */
  tab: string;
  title: string;
  written: boolean;
}

/** A guide's data as its file holds it: every value is still to be checked. */
type Data = Record<string, unknown>;

type PictureBlock = Extract<GuideBlock, { type: 'picture' }>;

function fail(path: string, message: string): never {
  throw new Error(`The guide's ${path} ${message}`);
}

function text(value: unknown, path: string): string {
  if (typeof value !== 'string') {
    fail(path, 'is not text.');
  }
  return value as string;
}

function whole(value: unknown, path: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    fail(path, 'is not a number.');
  }
  return value as number;
}

/** A share of the picture's width or height, 0 to 100. */
function share(value: unknown, path: string): number {
  const number = whole(value, path);
  if (number < 0 || number > 100) {
    fail(path, 'is not between 0 and 100.');
  }
  return number;
}

function list(value: unknown, path: string): unknown[] {
  return Array.isArray(value) ? value : fail(path, 'is not a list.');
}

function record(value: unknown, path: string): Data {
  return typeof value === 'object' && value !== null ? (value as Data) : fail(path, 'is missing.');
}

/** The marks are numbered 1, 2, 3 in order, and every one has its explanation. */
function numbered(picture: GuidePicture, items: GuideItem[], path: string): void {
  const marks = [...picture.markers.map((marker) => marker.n)].sort((a, b) => a - b);
  if (marks.some((n, index) => n !== index + 1)) {
    fail(`${path}.markers`, 'are not numbered 1, 2, 3 in order.');
  }
  if (marks.join() !== [...items.map((item) => item.n)].sort((a, b) => a - b).join()) {
    fail(`${path}.items`, "do not have the numbers of the picture's markers.");
  }
  picture.markers.forEach((marker) => {
    share(marker.x, `${path}.marker ${marker.n}.x`);
    share(marker.y, `${path}.marker ${marker.n}.y`);
  });
}

function readBlock(value: unknown, path: string): GuideBlock {
  const block = record(value, path);
  const type = text(block['type'], `${path}.type`);
  if (type === 'paragraph') {
    return { type, text: text(block['text'], `${path}.text`) };
  }
  if (type === 'steps') {
    const steps = list(block['steps'], `${path}.steps`);
    if (!steps.length) {
      fail(`${path}.steps`, 'is empty.');
    }
    return {
      type,
      heading: text(block['heading'], `${path}.heading`),
      steps: steps.map((step, at) => text(step, `${path}.step ${at + 1}`)),
    };
  }
  if (type === 'notes') {
    const notes = list(block['notes'], `${path}.notes`).map((note, at) => record(note, `${path}.note ${at + 1}`));
    if (!notes.length) {
      fail(`${path}.notes`, 'is empty.');
    }
    return {
      type,
      heading: text(block['heading'], `${path}.heading`),
      ...(block['intro'] === undefined ? {} : { intro: text(block['intro'], `${path}.intro`) }),
      notes: notes.map((note, at) => ({
        title: text(note['title'], `${path}.note ${at + 1}.title`),
        text: text(note['text'], `${path}.note ${at + 1}.text`),
      })),
    };
  }
  if (type === 'quote') {
    return {
      type,
      ...(block['heading'] === undefined ? {} : { heading: text(block['heading'], `${path}.heading`) }),
      text: text(block['text'], `${path}.text`),
      ...(block['after'] === undefined ? {} : { after: text(block['after'], `${path}.after`) }),
    };
  }
  if (type !== 'picture') {
    fail(`${path}.type`, `"${type}" is not a kind of block.`);
  }
  const source = record(block['picture'], `${path}.picture`);
  const marks = list(source['markers'], `${path}.picture.markers`);
  const entries = list(block['items'], `${path}.items`);
  const picture: GuidePicture = {
    file: text(source['file'], `${path}.picture.file`),
    alt: text(source['alt'], `${path}.picture.alt`),
    width: whole(source['width'], `${path}.picture.width`),
    height: whole(source['height'], `${path}.picture.height`),
    caption: text(source['caption'], `${path}.picture.caption`),
    markers: marks.map((mark, at): GuideMarker => {
      const marker = record(mark, `${path}.marker ${at + 1}`);
      return {
        n: whole(marker['n'], `${path}.marker ${at + 1}.n`),
        x: share(marker['x'], `${path}.marker ${at + 1}.x`),
        y: share(marker['y'], `${path}.marker ${at + 1}.y`),
      };
    }),
  };
  const items: GuideItem[] = entries.map((entry, at) => {
    const item = record(entry, `${path}.item ${at + 1}`);
    return {
      n: whole(item['n'], `${path}.item ${at + 1}.n`),
      title: text(item['title'], `${path}.item ${at + 1}.title`),
      text: text(item['text'], `${path}.item ${at + 1}.text`),
    };
  });
  const result: PictureBlock = {
    type,
    ...(block['heading'] === undefined ? {} : { heading: text(block['heading'], `${path}.heading`) }),
    picture,
    items,
  };
  numbered(picture, items, `${path}.picture`);
  return result;
}

/** Reads a guide's data and names what is wrong with it; tests/test_guides.py checks the same on the file. */
export function readGuide(value: unknown): Guide {
  const data = record(value, 'guide');
  const id = text(data['id'], 'id');
  const blocks = list(data['blocks'], `guide ${id}.blocks`);
  if (!blocks.length) {
    fail(`guide ${id}.blocks`, 'is empty.');
  }
  return {
    id,
    title: text(data['title'], `guide ${id}.title`),
    intro: text(data['intro'], `guide ${id}.intro`),
    blocks: blocks.map((block, at) => readBlock(block, `guide ${id}, block ${at + 1}`)),
  };
}
