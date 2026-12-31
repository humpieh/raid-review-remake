import { inTheDesktopWindow, removeEarlierServiceWorker } from './service-worker';

/** The app's startup in the desktop window (core/service-worker.ts): the mark it reads, and what it removes. */
describe('the service worker of an earlier build, in the desktop window', () => {
  const mark = () => {
    const meta = document.createElement('meta');
    meta.name = 'raid-review-desktop';
    meta.content = '1';
    document.head.append(meta);
  };
  afterEach(() => document.querySelectorAll('meta[name="raid-review-desktop"]').forEach((meta) => meta.remove()));

  it('is told by the mark the server puts in the page it serves there', () => {
    expect(inTheDesktopWindow()).toBe(false);           // the hosted site's page carries no mark
    mark();
    expect(inTheDesktopWindow()).toBe(true);
  });

  it('is removed: the registrations and the caches, after its script was fetched afresh', async () => {
    const calls: string[] = [];
    const worker = {
      getRegistrations: async () => [
        { unregister: async () => { calls.push('unregister'); return true; } },
        { unregister: async () => true },
      ],
    };
    const storage = {
      keys: async () => ['one', 'two', 'three'],
      delete: async (key: string) => { calls.push(`delete ${key}`); return true; },
    };
    Object.defineProperty(navigator, 'serviceWorker', { value: worker, configurable: true });
    Object.defineProperty(globalThis, 'caches', { value: storage, configurable: true });
    const realFetch = globalThis.fetch;
    globalThis.fetch = (async (url: string, init: RequestInit) => {
      calls.push(`fetch ${url} ${init.cache}`);
      return new Response('');
    }) as typeof fetch;
    try {
      expect(await removeEarlierServiceWorker('/live/')).toEqual({ registrations: 2, caches: 3 });
    } finally {
      globalThis.fetch = realFetch;
    }
    expect(calls).toEqual(['fetch /live/ngsw-worker.js reload', 'unregister', 'delete one', 'delete two', 'delete three']);
  });

  it('is nothing to do where the browser has no service workers at all', async () => {
    Object.defineProperty(navigator, 'serviceWorker', { value: undefined, configurable: true });
    expect(await removeEarlierServiceWorker()).toEqual({ registrations: 0, caches: 0 });
  });
});
