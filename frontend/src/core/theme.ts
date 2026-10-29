export type Theme = 'light' | 'dark';

const KEY = 'logistics_theme';

// Light by default; the choice is remembered on this device.
export function getTheme(): Theme {
  try {
    return localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

export function applyTheme(theme: Theme = getTheme()): Theme {
  document.documentElement.dataset.theme = theme;
  return theme;
}

export function setTheme(theme: Theme): Theme {
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // Private mode: the choice lasts for this page only.
  }
  return applyTheme(theme);
}
