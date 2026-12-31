import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import {
  TesterAbility,
  TesterAbilityAnswer,
  TesterKeptRead,
  TesterLiveAnswer,
  TesterPull,
  TesterPullAnswer,
  TesterReport,
  TesterRule,
  Verdict,
} from './rule-tester.model';

/** "18 Dec 2026": a day as European time, whatever the browser is set to. */
const DAY = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'Europe/Stockholm',
});
/** "18 Dec 2026, 19:04": a moment on a 24-hour clock, as European time (owner's rule). */
const MOMENT = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: 'Europe/Stockholm',
});

const VERDICT_TEXT: Record<Verdict, string> = {
  counted: 'Counted',
  joined: 'Same hit',
  'left out': 'Left out',
};

/**
 * The rule tester (owner, 2026-12-25): one pull, and why the site counts what it counts in it. An imported
 * pull shows the records the site holds of it with the rule's verdict on each; any pull can also be read
 * straight from Warcraft Logs, to find a new boss's ability ids and patterns. A read from Warcraft Logs is
 * kept by the site until it is removed from this page (owner, 2026-12-30), so opening a pull again costs
 * nothing. Admin-only: the route guard sends everyone else to the dashboard.
 */
@Component({
  selector: 'app-rule-tester-page',
  imports: [FilterBarComponent],
  templateUrl: './rule-tester.page.html',
  styleUrl: './rule-tester.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RuleTesterPage implements OnInit {
  private readonly api = inject(ApiService);

  protected readonly link = signal('');
  protected readonly opening = signal(false);
  /** What is under way: a pull from the site, or a pull or an ability from Warcraft Logs. */
  protected readonly busy = signal<'pull' | 'live' | 'ability' | null>(null);
  protected readonly error = signal<ApiError | null>(null);

  protected readonly report = signal<TesterReport | null>(null);
  /** The pull picked in the report's list, by its fight id on Warcraft Logs. */
  protected readonly picked = signal<number | null>(null);
  /** An imported pull's answer, from the site's own rows. */
  protected readonly pull = signal<TesterPullAnswer | null>(null);
  /** The picked pull's abilities, read from Warcraft Logs. */
  protected readonly live = signal<TesterLiveAnswer | null>(null);
  protected readonly ability = signal<TesterAbilityAnswer | null>(null);
  /** The pulls read from Warcraft Logs that the site keeps, newest first. */
  protected readonly kept = signal<TesterKeptRead[]>([]);
  /** The kept read being removed, by its key. */
  protected readonly removing = signal<string | null>(null);

  protected readonly recordRule = signal('');
  protected readonly recordPlayer = signal('');
  protected readonly recordVerdict = signal<'' | Verdict>('');

  protected readonly pickedPull = computed<TesterPull | null>(
    () => this.report()?.pulls.find((pull) => pull.wcl_fight_id === this.picked()) ?? null,
  );

  protected readonly warcraftLogsLink = computed(
    () =>
      this.report() && this.picked() != null
        ? `https://www.warcraftlogs.com/reports/${this.report()!.code}#fight=${this.picked()}`
        : null,
  );

  /** The boss's rules on the site: with an imported pull's answer, else with the pull read from Warcraft Logs. */
  protected readonly rules = computed<TesterRule[]>(() => this.pull()?.mechanics ?? this.live()?.rules ?? []);

  /** What the record filters offer: the rules and the players among the pull's records. */
  protected readonly recordOptions = computed(() => {
    const records = this.pull()?.records ?? [];
    return {
      rules: [...new Set(records.map((record) => record.label))].sort(),
      players: [...new Set(records.map((record) => record.raider))].sort(),
    };
  });

  protected readonly recordsShown = computed(() => {
    const rule = this.recordRule();
    const player = this.recordPlayer();
    const verdict = this.recordVerdict();
    return (this.pull()?.records ?? []).filter(
      (record) =>
        (!rule || record.label === rule) &&
        (!player || record.raider === player) &&
        (!verdict || record.verdict === verdict),
    );
  });

  protected readonly verdictCounts = computed(() => {
    const counts = { counted: 0, joined: 0, leftOut: 0 };
    for (const record of this.pull()?.records ?? []) {
      if (record.verdict === 'counted') {
        counts.counted += 1;
      } else if (record.verdict === 'joined') {
        counts.joined += 1;
      } else {
        counts.leftOut += 1;
      }
    }
    return counts;
  });

  ngOnInit(): void {
    void this.loadReads();
  }

  protected readKey(read: TesterKeptRead): string {
    return `${read.report_code}#${read.wcl_fight_id}`;
  }

  /** Whether a kept read is of the pull that is open. */
  protected keptIsShown(read: TesterKeptRead): boolean {
    return this.report()?.code === read.report_code && this.picked() === read.wcl_fight_id;
  }

  /** Open the report on that pull. Its abilities come from the kept read; Warcraft Logs is asked for the
   * report's list alone, and only when the site hasn't imported the report. */
  protected async openKept(read: TesterKeptRead): Promise<void> {
    this.link.set(`https://www.warcraftlogs.com/reports/${read.report_code}#fight=${read.wcl_fight_id}`);
    await this.open();
  }

  protected async loadReads(): Promise<void> {
    try {
      this.kept.set((await this.api.ruleTesterReads()).reads);
    } catch {
      // The list is a convenience: the rest of the page works without it.
    }
  }

  /** Opens the report at the address. One whose address names a pull opens on that pull. */
  protected async open(): Promise<void> {
    const link = this.link().trim();
    if (!link || this.opening()) {
      return;
    }
    this.opening.set(true);
    this.error.set(null);
    try {
      const report = await this.api.ruleTesterReport(link);
      this.report.set(report);
      this.picked.set(null);
      this.pull.set(null);
      this.live.set(null);
      this.ability.set(null);
      this.clearRecordFilters();
      const named = report.pulls.find((pull) => pull.wcl_fight_id === report.fight);
      if (named) {
        await this.choose(named);
      }
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.opening.set(false);
    }
  }

  protected async choose(summary: TesterPull): Promise<void> {
    this.picked.set(summary.wcl_fight_id);
    this.live.set(null);
    this.ability.set(null);
    this.clearRecordFilters();
    if (summary.imported && summary.id != null) {
      await this.readPull(summary.id);
    } else {
      await this.readLive();
    }
  }

  /** An imported pull from the site's own rows: every record of it with the rule's verdict. */
  protected async readPull(fightId: number): Promise<void> {
    this.busy.set('pull');
    this.error.set(null);
    try {
      this.pull.set(await this.api.ruleTesterPull(fightId));
    } catch (error) {
      this.pull.set(null);
      this.error.set(toApiError(error));
    } finally {
      this.busy.set(null);
    }
  }

  /** The picked pull straight from Warcraft Logs: the abilities that hit the players. */
  protected async readLive(): Promise<void> {
    const code = this.report()?.code;
    const fight = this.picked();
    if (!code || fight == null || this.busy()) {
      return;
    }
    this.busy.set('live');
    this.error.set(null);
    try {
      this.live.set(await this.api.ruleTesterLive(code, fight));
      await this.loadReads();      // the read is kept now
    } catch (error) {
      this.live.set(null);
      this.error.set(toApiError(error));
    } finally {
      this.busy.set(null);
    }
  }

  /** Read the pull from Warcraft Logs now, in place of the kept read (it costs points). */
  protected async readAgain(): Promise<void> {
    const code = this.report()?.code;
    const fight = this.picked();
    if (!code || fight == null || this.busy()) {
      return;
    }
    this.busy.set('live');
    this.error.set(null);
    try {
      this.live.set(await this.api.ruleTesterReadAgain(code, fight));
      this.ability.set(null);      // the records open were cut from the read before
      await this.loadReads();
    } catch (error) {
      this.error.set(toApiError(error));      // what was read before stays
    } finally {
      this.busy.set(null);
    }
  }

  /** Take a kept read away. Of the pull that is open: what was read from it closes. */
  protected async removeRead(read: TesterKeptRead): Promise<void> {
    if (this.busy() || this.removing()) {
      return;
    }
    this.removing.set(this.readKey(read));
    this.error.set(null);
    try {
      const answer = await this.api.ruleTesterRemoveRead(read.report_code, read.wcl_fight_id);
      this.kept.set(answer.reads);
      if (this.keptIsShown(read)) {
        this.live.set(null);
        this.ability.set(null);
      }
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.removing.set(null);
    }
  }

  /** The button in the card of what was read: the kept read of the pull that is open. */
  protected removeShownRead(): void {
    const code = this.report()?.code;
    const live = this.live();
    if (code && live) {
      void this.removeRead({
        report_code: code,
        wcl_fight_id: live.pull.wcl_fight_id,
        boss: live.pull.boss,
        difficulty: live.pull.difficulty,
        events: live.events,
        read_at: live.read_at,
      });
    }
  }

  /** One ability's records in the picked pull, read from Warcraft Logs. */
  protected async readAbility(kind: 'damage' | 'debuff', abilityId: number): Promise<void> {
    const code = this.report()?.code;
    const fight = this.picked();
    if (!code || fight == null || this.busy()) {
      return;
    }
    this.busy.set('ability');
    this.error.set(null);
    try {
      this.ability.set(await this.api.ruleTesterAbility(code, fight, kind, abilityId));
    } catch (error) {
      this.ability.set(null);
      this.error.set(toApiError(error));
    } finally {
      this.busy.set(null);
    }
  }

  /** The wipe limit picked in the filter bar: verdicts are judged at it, so what is open is read again. */
  protected async limitPicked(): Promise<void> {
    const open = this.ability();
    const kind = open?.ability.kind ?? null;
    const abilityId = open?.ability.ability_id ?? null;
    const picked = this.pickedPull();
    if (picked?.imported && picked.id != null) {
      await this.readPull(picked.id);
    } else if (this.live()) {
      await this.readLive();
    }
    if (kind && abilityId != null && this.ability()) {
      await this.readAbility(kind, abilityId);
    }
  }

  protected isAbilityOpen(kind: string, abilityId: number): boolean {
    const open = this.ability();
    return !!open && open.ability.kind === kind && open.ability.ability_id === abilityId;
  }

  /** Who cast it; a boss or NPC with its game id, which is what a wipe trigger names it by. */
  protected castByText(row: TesterAbility): string {
    const names = row.cast_by.map((cast) =>
      cast.game_id != null && cast.kind !== 'player' ? `${cast.name} (id ${cast.game_id})` : cast.name,
    );
    return row.cast_by_more ? `${names.join(', ')} and ${row.cast_by_more} more` : names.join(', ');
  }

  /** "damage 111; debuff 222": what a rule counts, in the words of its definition. */
  protected sourcesText(rule: TesterRule): string {
    return rule.sources.map(([kind, id]) => `${kind} ${id}`).join('; ');
  }

  /** The rest of what a rule says, one line each. */
  protected ruleNotes(rule: TesterRule): string[] {
    const notes: string[] = [];
    if (rule.excludes.length) {
      notes.push(`not counted for ${rule.excludes.join(' or ')}`);
    }
    if (rule.application_gap_ms) {
      notes.push(`one hit per application: records under ${rule.application_gap_ms / 1000} s apart are one`);
    }
    if (rule.ticks_only) {
      notes.push('ticks only');
    }
    if (rule.skip_ticks) {
      notes.push('the hit, not the ticks after it');
    }
    if (rule.carrier_debuff) {
      notes.push(`only while carrying ${rule.carrier_debuff}`);
    }
    for (const [abilityId, players] of rule.first_players) {
      notes.push(`the first ${players} player${players === 1 ? '' : 's'} hit by ${abilityId}, their first hit alone`);
    }
    if (rule.soak) {
      notes.push(`what lands around the planned soak (cast ${rule.soak[0]}) is not a mistake`);
    }
    if (rule.same_as.length === 2) {
      notes.push(`the same mistake as ${rule.same_as[0]} (${rule.same_as[1]})`);
    } else if (rule.same_as.length) {
      notes.push(`the same mistake as ${rule.same_as.join(' ')}`);
    }
    if (rule.difficulties.length) {
      notes.push(`${rule.difficulties.join(' and ')} only`);
    }
    const unless = rule.unless_marked;
    if (unless && unless.length === 2) {
      notes.push(`only for a player not marked by ${unless[0]} in the ${unless[1] / 1000} s before`);
    }
    const after = rule.after_marked;
    if (after && after.length === 2) {
      notes.push(`only for a player marked by ${after[0]} in the ${after[1] / 1000} s before`);
    }
    const wave = rule.wave;
    if (wave) {
      notes.push(`only ${wave[1] / 1000} to ${wave[2] / 1000} s after ${wave[0]} landed on anyone`);
    }
    for (const [abilityId, before, after] of rule.not_with ?? []) {
      notes.push(`not beside the player's own hit by ${abilityId} (${before / 1000} s before to ${after / 1000} s after)`);
    }
    return notes;
  }

  protected verdictText(verdict: Verdict): string {
    return VERDICT_TEXT[verdict];
  }

  /** "2nd", as the site says which death loses a pull. */
  protected ordinal(n: number): string {
    const tail = n % 100;
    const ending = tail >= 11 && tail <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th');
    return `${n}${ending}`;
  }

  /** "1:05": a moment in a pull. */
  protected clock(ms: number | null | undefined): string {
    if (ms == null) {
      return '—';
    }
    const seconds = Math.max(0, Math.floor(ms / 1000));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }

  protected amountText(amount: number | null | undefined): string {
    return amount == null ? '—' : Math.round(amount).toLocaleString('en-GB');
  }

  /**
   * "18 Dec 2026, 19:04": a moment on Warcraft Logs, in European time. A day the site stores without a time
   * zone is shown as that day.
   */
  protected whenText(iso: string | null | undefined): string {
    if (!iso) {
      return '';
    }
    const zoned = /(?:Z|[+-]\d\d:\d\d)$/.test(iso);
    return (zoned ? MOMENT : DAY).format(new Date(zoned ? iso : `${iso.slice(0, 10)}T12:00:00Z`));
  }

  protected inputValue(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  protected selectValue(event: Event): string {
    return (event.target as HTMLSelectElement).value;
  }

  /** The verdict filter: one of the three, or every verdict. */
  protected pickVerdict(event: Event): void {
    this.recordVerdict.set(this.selectValue(event) as '' | Verdict);
  }

  private clearRecordFilters(): void {
    this.recordRule.set('');
    this.recordPlayer.set('');
    this.recordVerdict.set('');
  }
}
