import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { ContextService } from './context.service';

/** The combat-log watcher is for admins; the Angular app itself is for every signed-in officer. */
export const adminOnly: CanActivateFn = async () => {
  const context = inject(ContextService);
  const router = inject(Router);
  if (!context.context()) {
    await context.load();
  }
  const officer = context.context()?.officer;
  return officer?.is_admin === false ? router.createUrlTree(['/dashboard']) : true;
};
