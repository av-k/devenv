'use strict';

// Loaded in <head> before the style sheet: the stored theme is on <html> before the first paint.
const THEME_STORAGE_KEY = 'devenv-panel-theme';
const FORCED_THEMES = ['light', 'dark'];
const SYSTEM_THEME = 'system';

function storedTheme() {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    return FORCED_THEMES.includes(stored) ? stored : SYSTEM_THEME;
  } catch {
    return SYSTEM_THEME; // the browser blocks the storage
  }
}

function showTheme(theme) {
  if (FORCED_THEMES.includes(theme)) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}

function chooseTheme(theme) {
  showTheme(theme);
  try {
    if (FORCED_THEMES.includes(theme)) localStorage.setItem(THEME_STORAGE_KEY, theme);
    else localStorage.removeItem(THEME_STORAGE_KEY);
  } catch {
    // The choice then holds until the next reload.
  }
}

showTheme(storedTheme());
