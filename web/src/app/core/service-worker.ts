/** The app's service worker in the desktop window: none. The window keeps its storage between launches and its
 *  server is on the same computer, so a worker has nothing to cache for it there: a stored shell would only
 *  outlive an update. Until 31 December 2026 the desktop app registered the worker as the hosted site does, and
 *  a window that ran such a build still holds it. The server marks the page it serves in the desktop window
 *  (app/main.py puts a meta tag in it); the app then registers no worker (app.config.ts) and, when it starts,
 *  removes what an earlier build left. On the hosted site none of this is touched. */
export function inTheDesktopWindow(doc: Document = document): boolean {
  return doc.querySelector('meta[name="raid-review-desktop"]') !== null;
}

/** Removes what the service worker of an earlier build left in this browser: its registrations and its caches.
 *  A browser may keep the real worker's script in its ordinary cache for a day, so that copy is fetched afresh
 *  first (the server's answer now is a worker that removes itself, app/main.py). Fails quietly: the app works
 *  without a worker either way. */
export async function removeEarlierServiceWorker(root: string = '/live/'): Promise<{ registrations: number; caches: number }> {
  const removed = { registrations: 0, caches: 0 };
  if (!navigator.serviceWorker) return removed;              // a browser without service workers
  await fetch(`${root}ngsw-worker.js`, { cache: 'reload' }).catch(() => undefined);
  for (const registration of await navigator.serviceWorker.getRegistrations()) {
    removed.registrations += 1;
    await registration.unregister().catch(() => false);
  }
  for (const key of await caches.keys()) {
    removed.caches += 1;
    await caches.delete(key);
  }
  return removed;
}
