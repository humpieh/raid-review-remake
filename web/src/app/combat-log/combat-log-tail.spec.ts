import { CombatLogTail } from './combat-log-tail';

const encoder = new TextEncoder();
const pull = (name: string, difficulty = 16) =>
  `12/19/2026 18:19:12.4909  ENCOUNTER_END,3420,"${name}",${difficulty},20,0,225676\n`;

describe('CombatLogTail', () => {
  it('reads the first file from its end, so earlier pulls are not news', () => {
    const tail = new CombatLogTail();
    expect(tail.startFile('WoWCombatLog-1.txt', 500)).toBe(500);
  });

  it('reads a file started later from its start', () => {
    const tail = new CombatLogTail();
    tail.startFile('WoWCombatLog-1.txt', 500);
    expect(tail.startFile('WoWCombatLog-2.txt', 40)).toBe(0);
  });

  it('reads a file again when it got smaller (it was replaced)', () => {
    const tail = new CombatLogTail();
    tail.startFile('WoWCombatLog-1.txt', 500);
    tail.push(encoder.encode('x'.repeat(100)), 'WoWCombatLog-1.txt');
    expect(tail.startFile('WoWCombatLog-1.txt', 600)).toBe(600);
    expect(tail.startFile('WoWCombatLog-1.txt', 20)).toBe(0);
  });

  it('reports the pull ends in what it was fed', () => {
    const tail = new CombatLogTail();
    tail.startFile('WoWCombatLog-1.txt', 0);
    const text = '12/19/2026 18:19:07.4790  COMBAT_LOG_VERSION,22,ADVANCED_LOG_ENABLED,0\n' + pull('Sszorak');
    const pullEnds = tail.push(encoder.encode(text), 'WoWCombatLog-1.txt');
    expect(pullEnds.length).toBe(1);
    expect(pullEnds[0].encounter.name).toBe('Sszorak');
    expect(pullEnds[0].encounter.difficulty).toBe(16);
    expect(pullEnds[0].file).toBe('WoWCombatLog-1.txt');
  });

  it('keeps a line that is not finished yet until the rest of it arrives', () => {
    const tail = new CombatLogTail();
    tail.startFile('WoWCombatLog-1.txt', 0);
    const whole = pull('The Coiled Altar');
    const cut = whole.indexOf(',225676');
    expect(tail.push(encoder.encode(whole.slice(0, cut)), 'WoWCombatLog-1.txt')).toEqual([]);
    const pullEnds = tail.push(encoder.encode(whole.slice(cut)), 'WoWCombatLog-1.txt');
    expect(pullEnds.map((p) => p.encounter.name)).toEqual(['The Coiled Altar']);
  });

  it('reads a name correctly even when a character is split between two reads', () => {
    const tail = new CombatLogTail();
    tail.startFile('WoWCombatLog-1.txt', 0);
    const bytes = encoder.encode(pull('Nék‘zali')); // é takes two bytes in UTF-8, ‘ three
    const firstByteOfÉ = bytes.findIndex((byte) => byte >= 0x80);
    const first = tail.push(bytes.slice(0, firstByteOfÉ + 1), 'WoWCombatLog-1.txt'); // é cut in half
    const second = tail.push(bytes.slice(firstByteOfÉ + 1), 'WoWCombatLog-1.txt');
    expect(first).toEqual([]);
    expect(second[0]?.encounter.name).toBe('Nék‘zali');
  });

  it('forgets a half-read line when a new file starts', () => {
    const tail = new CombatLogTail();
    tail.startFile('WoWCombatLog-1.txt', 0);
    tail.push(encoder.encode(pull('Sszorak').slice(0, 30)), 'WoWCombatLog-1.txt');
    tail.startFile('WoWCombatLog-2.txt', 0);
    const pullEnds = tail.push(encoder.encode(pull('Ula‘tek')), 'WoWCombatLog-2.txt');
    expect(pullEnds.map((p) => p.encounter.name)).toEqual(['Ula‘tek']);
  });
});
