import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { ApiError, ApiService, OfficerRow, toApiError } from '../core/api';

/** Officers: who may sign in. Admin-only; the Angular route guard sends everyone else to the dashboard. */
@Component({
  selector: 'app-officers-page',
  templateUrl: './officers.page.html',
  styleUrl: './officers.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class OfficersPage implements OnInit {
  private readonly api = inject(ApiService);

  protected readonly me = signal<{ id: number; username: string } | null>(null);
  protected readonly officers = signal<OfficerRow[]>([]);
  protected readonly username = signal('');
  protected readonly adding = signal(false);
  protected readonly busy = signal<number | null>(null);
  protected readonly notice = signal<string | null>(null);
  protected readonly error = signal<ApiError | null>(null);

  ngOnInit(): void {
    void this.load();
  }

  protected async load(): Promise<void> {
    try {
      const answer = await this.api.officers();
      this.me.set(answer.me);
      this.officers.set(answer.officers);
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected async addOfficer(): Promise<void> {
    const username = this.username().trim();
    if (!username) {
      return;
    }
    this.adding.set(true);
    this.error.set(null);
    try {
      const answer = await this.api.addOfficer(username);
      this.officers.set(answer.officers);
      this.notice.set(answer.message);
      this.username.set('');
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.adding.set(false);
    }
  }

  protected async newPassword(officer: OfficerRow): Promise<void> {
    await this.act(officer, () => this.api.newOfficerPassword(officer.id));
  }

  protected async toggleAdmin(officer: OfficerRow): Promise<void> {
    await this.act(officer, () => this.api.toggleOfficerAdmin(officer.id));
  }

  protected async toggleDisabled(officer: OfficerRow): Promise<void> {
    if (!officer.disabled && !confirm(`Disable ${officer.username}? Their sign-ins will be ended.`)) {
      return;
    }
    await this.act(officer, () => this.api.toggleOfficerDisabled(officer.id));
  }

  protected async endSessions(officer: OfficerRow): Promise<void> {
    await this.act(officer, () => this.api.endOfficerSessions(officer.id));
  }

  private async act(officer: OfficerRow, call: () => Promise<{ officers: OfficerRow[]; message: string }>): Promise<void> {
    this.busy.set(officer.id);
    this.error.set(null);
    this.notice.set(null);
    try {
      const answer = await call();
      this.officers.set(answer.officers);
      this.notice.set(answer.message);
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.busy.set(null);
    }
  }

  protected dateText(value: string | null): string {
    if (!value) {
      return 'never';
    }
    return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
      .format(new Date(value));
  }

  protected inputValue(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }
}
