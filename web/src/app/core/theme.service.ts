import { Injectable, signal } from '@angular/core';

export type Theme = 'light' | 'dark';

/** Where the choice is kept in this browser. A key of its own since dark became the default, on 24 December 2026: a
 * choice saved before that was made with light as the default, and does not carry over. The script at the head of
 * index.html, which applies the theme before the page paints, uses the same key and the same default. */
const STORAGE_KEY = 'rr-theme-v2';
const DEFAULT: Theme = 'dark';

function readTheme(): Theme {
  if (typeof document === 'undefined') {
    return DEFAULT;
  }
  const attr = document.documentElement.getAttribute('data-bs-theme');
  if (attr === 'dark' || attr === 'light') {
    return attr;
  }
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'dark' || stored === 'light') {
      return stored;
    }
  } catch {
    // private mode / storage unavailable
  }
  return DEFAULT;
}

/** The light/dark choice shared by the Angular pages, kept in this browser. Dark is the default. */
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
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // private mode / storage unavailable: the choice lasts for this page
    }
  }
}
