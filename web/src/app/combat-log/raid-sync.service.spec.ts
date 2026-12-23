import { MYTHIC_RAID } from './combat-log-parser';
import { RaidSyncService } from './raid-sync.service';

type Answer = unknown;
type Reply = (url: string, runsSoFar: number) => Answer;

/** A Raid Review to ask: every request is remembered and answered as told. */
function raidReview(reply: Reply, status = 200): {
  calls: { url: string; body: unknown }[];
  fetchLike: typeof fetch;
} {
  const calls: { url: string; body: unknown }[] = [];
  const fetchLike = (async (url: string, init?: RequestInit) => {
    calls.push({ url, body: init?.body ? JSON.parse(String(init.body)) : null });
    const runs = calls.filter((call) => call.url === '/wcl/import/run').length;
    const data = reply(url, runs);
    return { ok: status < 400, status, json: async () => data } as Response;
  }) as typeof fetch;
  return { calls, fetchLike };
}

/** Lets the asking run to its end (its waits are removed in these tests). */
async function settled(): Promise<void> {
  for (let i = 0; i < 20; i++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

function watcher(reply: Reply, status = 200) {
  const review = raidReview(reply, status);
  const service = new RaidSyncService();
  (service as unknown as { request: typeof fetch }).request = review.fetchLike;
  (service as unknown as { pause: () => Promise<void> }).pause = async () => {};
  const run = () => review.calls.filter((call) => call.url === '/wcl/import/run').length;
  return { service, calls: review.calls, run };
}

const pull = { difficulty: MYTHIC_RAID, name: 'Sszorak', kill: false };
const told = { url: '/wcl/live/pull-ended', body: pull };

describe('RaidSyncService', () => {
  it('reports a raid pull the moment it ends, then asks the queue to run until the pull is in', async () => {
    // Warcraft Logs has the pull by the server's second look: one pull comes in, and the queue is worked empty.
    const { service, calls, run } = watcher((url, runs) =>
      url === '/wcl/live/pull-ended'
        ? { ok: true, live: ['skitsamma'], retry_in: [3, 8, 15] }
        : runs === 2
          ? { active: true, importedPulls: 1 }
          : { active: false, importedPulls: 0 },
    );
    await service.pullEnded(pull);
    expect(service.status()).toBe('Pull ended: looking for it on Warcraft Logs…');
    await settled();
    expect(calls[0]).toEqual(told);
    expect(run()).toBe(3); // at 3 s (nothing yet), at 8 s (the pull came in, more to do), once more until empty
    expect(service.status()).toBe('Imported.');
  });

  it('gives up when Warcraft Logs does not have the pull by the last look', async () => {
    const { service, run } = watcher((url) =>
      url === '/wcl/live/pull-ended' ? { ok: true, live: ['skitsamma'], retry_in: [3, 8, 15] } : { active: false },
    );
    await service.pullEnded(pull);
    await settled();
    expect(run()).toBe(3);
    expect(service.status()).toContain('does not have the pull yet');
  });

  it('stops while Warcraft Logs is limiting requests', async () => {
    const { service, run } = watcher((url) =>
      url === '/wcl/live/pull-ended'
        ? { ok: true, live: ['skitsamma'], retry_in: [3, 8] }
        : { active: true, waitingForWcl: '2026-12-23T18:30:00+00:00' },
    );
    await service.pullEnded(pull);
    await settled();
    expect(run()).toBe(1);
    expect(service.status()).toContain('limiting requests until');
    expect(service.status()).toMatch(/\d\d:\d\d/); // the time, in a 24-hour clock
  });

  it('says so when live mode is off in Raid Review, and asks for nothing', async () => {
    const { service, run } = watcher(() => ({ ok: true, live: [] }));
    await service.pullEnded(pull);
    await settled();
    expect(run()).toBe(0);
    expect(service.status()).toContain('live mode on');
  });

  it('says how to get in when Raid Review is not open to this browser', async () => {
    const { service, run } = watcher(() => ({}), 403);
    await service.pullEnded(pull);
    await settled();
    expect(run()).toBe(0);
    expect(service.status()).toContain('access key');
  });

  it('reports Heroic and Mythic raid pulls and no others', async () => {
    const { service, calls } = watcher(() => ({ ok: true, live: [] }));
    await service.pullEnded({ difficulty: 8, name: 'The Stonevault', kill: true }); // a Mythic dungeon
    await service.pullEnded({ difficulty: 17, name: 'Sszorak', kill: true }); // LFR: not followed
    expect(calls).toEqual([]);
    await service.pullEnded({ difficulty: 14, name: 'Sszorak', kill: true }); // Heroic
    expect(calls).toHaveLength(1);
    expect((calls[0].body as { difficulty: number }).difficulty).toBe(14);
  });
});
