import { ApplicationConfig, provideAppInitializer, provideBrowserGlobalErrorListeners, isDevMode } from '@angular/core';
import { provideRouter, withHashLocation } from '@angular/router';
import { provideServiceWorker } from '@angular/service-worker';
import { NEVER } from 'rxjs';
import { routes } from './app.routes';
import { inTheDesktopWindow, removeEarlierServiceWorker } from './core/service-worker';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    // Hash locations: the site serves the built files under /live/ with static file serving, so no server
    // rewrite is needed for the app's pages.
    provideRouter(routes, withHashLocation()),
    // The worker keeps the app's shell ready for the hosted site. In the desktop window it is left out, and the
    // one an earlier build registered is removed when the app starts (core/service-worker.ts).
    provideServiceWorker('ngsw-worker.js', {
      enabled: !isDevMode(),
      registrationStrategy: inTheDesktopWindow() ? () => NEVER : 'registerWhenStable:30000',
    }),
    provideAppInitializer(() => (inTheDesktopWindow() ? removeEarlierServiceWorker() : undefined)),
  ],
};
