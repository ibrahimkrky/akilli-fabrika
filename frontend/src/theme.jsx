import { useState } from 'react'
import { Icon } from './components/icons.jsx'

// Tema seçimi tarayıcıda saklanır; seçim yoksa işletim sisteminin tercihi kullanılır.
const KEY = 'fabrika-tema'

function stored() {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : null
  } catch {
    return null
  }
}

export function applyTheme(theme) {
  document.documentElement.dataset.theme = theme
}

export function initTheme() {
  const prefersLight = window.matchMedia?.('(prefers-color-scheme: light)').matches
  applyTheme(stored() || (prefersLight ? 'light' : 'dark'))
}

export function ThemeToggle({ className = '' }) {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || 'dark')
  const next = theme === 'dark' ? 'light' : 'dark'
  function toggle() {
    try {
      localStorage.setItem(KEY, next)
    } catch {
      // Saklanamazsa yalnızca bu oturum için değişir
    }
    applyTheme(next)
    setTheme(next)
  }
  const label = next === 'light' ? 'Açık temaya geç' : 'Koyu temaya geç'
  return (
    <button type="button" className={`theme-toggle ${className}`} onClick={toggle} title={label} aria-label={label}>
      <Icon name={next === 'light' ? 'sun' : 'moon'} size={20} />
    </button>
  )
}
