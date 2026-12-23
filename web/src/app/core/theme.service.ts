import { Injectable, signal } from '@angular/core';

export type Theme = 'light' | 'dark';

function readTheme(): Theme {
  if (typeof document === 'undefined') {
    return 'light';
  }
  const attr = document.documentElement.getAttribute('data-bs-theme');
  if (attr === 'dark' || attr === 'light') {
    return attr;
  }
  try {
    const stored = localStorage.getItem('rr-theme');
    if (stored === 'dark' || stored === 'light') {
      return stored;
    }
  } catch {
    // private mode / storage unavailable
  }
  return 'light';
}

/** The light/dark choice shared by the Angular pages, kept in this browser. */
@Injectable({ providedIn: 'root' })
export class ThemeService {
  readonly theme = signal<Theme>(readTheme());

  constructor() {
    if (typeof document !== 'undefined') {
      document.documentElement.setAttribute('data-bs-theme', this.theme());
    }
  }

  toggle(): void {
    this.set(this.theme() === 'dark' ? 'light' : 'dark');
  }

  set(theme: Theme): void {
    this.theme.set(theme);
    if (typeof document !== 'undefined') {
      document.documentElement.setAttribute('data-bs-theme', theme);
    }
    try {
      localStorage.setItem('rr-theme', theme);
    } catch {
      // private mode / storage unavailable: the choice lasts for this page
    }
  }
}
