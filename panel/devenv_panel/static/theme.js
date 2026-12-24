'use strict';

// Loaded in <head> before the style sheet: the stored theme is on <html> before the first paint.
const THEME_STORAGE_KEY = 'devenv-panel-theme';
const FORCED_THEMES = ['light', 'dark'];
const SYSTEM_THEME = 'system';

// A browser can block its storage: a choice then holds until the next reload.
function readStored(key, storageName = 'localStorage') {
  try {
    return window[storageName].getItem(key);
  } catch {
    return null;
  }
}

// null removes the value.
function writeStored(key, value, storageName = 'localStorage') {
  try {
    if (value === null) window[storageName].removeItem(key);
    else window[storageName].setItem(key, value);
  } catch {
    // Nothing to do: see readStored.
  }
}

function storedTheme() {
  const stored = readStored(THEME_STORAGE_KEY);
  return FORCED_THEMES.includes(stored) ? stored : SYSTEM_THEME;
}

function showTheme(theme) {
  if (FORCED_THEMES.includes(theme)) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}

function chooseTheme(theme) {
  showTheme(theme);
  writeStored(THEME_STORAGE_KEY, FORCED_THEMES.includes(theme) ? theme : null);
}

showTheme(storedTheme());
