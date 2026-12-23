import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { LiveLogService } from './live-log.service';
import { RaidSyncService } from './raid-sync.service';

@Component({
  selector: 'app-live-log',
  templateUrl: './live-log.component.html',
  styleUrl: './live-log.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LiveLogComponent {
  protected readonly live = inject(LiveLogService);
  protected readonly sync = inject(RaidSyncService);

  protected duration(fightMs: number): string {
    const seconds = Math.round(fightMs / 1000);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }

  protected latency(latencyMs: number, backlog: boolean): string {
    return backlog ? 'older line' : `${Math.max(0, latencyMs)} ms after WoW wrote it`;
  }
}
