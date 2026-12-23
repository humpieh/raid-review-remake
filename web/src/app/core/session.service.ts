import { Injectable, signal } from '@angular/core';

/**
 * Who is signed in on the hosted site. The officer sign-in phase wires this to the site's sign-in state; until
 * then the shell only needs to know there is a place for it.
 */
@Injectable({ providedIn: 'root' })
export class SessionService {
  /** null until the site has said; true when an officer is signed in. */
  readonly signedIn = signal<boolean | null>(null);
  readonly username = signal<string | null>(null);
  readonly isAdmin = signal(false);
}
