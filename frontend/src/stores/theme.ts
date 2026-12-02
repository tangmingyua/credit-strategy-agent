const STORAGE_KEY = 'csa-theme'

export type ThemeName = 'dark' | 'light'

export function currentTheme(): ThemeName {
  const value = document.documentElement.getAttribute('data-theme')
  return value === 'light' ? 'light' : 'dark'
}

export function applyTheme(theme: ThemeName): void {
  document.documentElement.setAttribute('data-theme', theme)
  try {
    localStorage.setItem(STORAGE_KEY, theme)
  } catch {
    // 忽略私密模式下的存储失败
  }
}

export function initTheme(): ThemeName {
  let theme: ThemeName = 'dark'
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored === 'light' || stored === 'dark') theme = stored
  } catch {
    theme = 'dark'
  }
  applyTheme(theme)
  return theme
}

export function toggleTheme(): ThemeName {
  const next: ThemeName = currentTheme() === 'dark' ? 'light' : 'dark'
  applyTheme(next)
  return next
}
