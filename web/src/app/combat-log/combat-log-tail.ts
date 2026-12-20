/**
 * The reading state for one combat-log folder: which file is being read, from where, and the line that
 * isn't finished yet. Kept apart from the file access so it can be tested without a real folder.
 *
 * Only the newest WoWCombatLog*.txt is read, from where the last read stopped. The first file seen is read
 * from its end: what was logged before the watcher started isn't news. A file started later
 * (/combatlog off and on) is read from the start. A file that got smaller was replaced and is read again.
 */
import { parseEncounterEnd } from './combat-log-parser';
import type { EncounterEnd } from './combat-log-parser';

export interface PullEnd {
  encounter: EncounterEnd;
  /** The file it was read from. */
  file: string;
}

export class CombatLogTail {
  /** The file being read. */
  private current: string | null = null;
  /** How many bytes of it were read. */
  private pos = 0;
  /** A line not finished yet. */
  private rest = '';
  private decoder = new TextDecoder();

  /** Where to read the given file from, given its size now. */
  startFile(name: string, size: number): number {
    if (this.current !== name) {
      this.pos = this.current === null ? size : 0;
      this.current = name;
      this.forgetLine();
    } else if (size < this.pos) {
      this.pos = 0; // the file was replaced
      this.forgetLine();
    }
    return this.pos;
  }

  /** Feeds bytes read from where `startFile` said; returns the pull ends in the lines completed by them. */
  push(bytes: Uint8Array, file: string): PullEnd[] {
    const text = this.decoder.decode(bytes, { stream: true });
    this.pos += bytes.byteLength;
    const lines = (this.rest + text).split('\n');
    this.rest = lines.pop() ?? '';
    const pullEnds: PullEnd[] = [];
    for (const line of lines) {
      const encounter = parseEncounterEnd(line);
      if (encounter) {
        pullEnds.push({ encounter, file });
      }
    }
    return pullEnds;
  }

  private forgetLine(): void {
    this.rest = '';
    this.decoder = new TextDecoder();
  }
}
