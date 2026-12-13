import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import { Icon } from './components/icons.jsx'

/**
 * İşlem bildirimleri (kaydedildi, etkinleştirildi, hata): sayfanın sol altında kısa süre görünür.
 * Alarm bildirimleri ayrıdır (alarms.jsx, sağ alt).
 */
const NotifyContext = createContext({ ok: () => {}, error: () => {} })
const DURATION = { ok: 4000, error: 8000 }

export function NotifyProvider({ children }) {
  const [items, setItems] = useState([])

  const remove = useCallback((key) => setItems((all) => all.filter((x) => x.key !== key)), [])
  const push = useCallback((kind, text) => {
    const key = `${Date.now()}-${Math.random()}`
    setItems((all) => [...all.slice(-3), { key, kind, text }])
    setTimeout(() => remove(key), DURATION[kind])
  }, [remove])

  const value = useMemo(() => ({ ok: (t) => push('ok', t), error: (t) => push('error', t) }), [push])

  return (
    <NotifyContext.Provider value={value}>
      {children}
      <div className="notices" role="status" aria-live="polite">
        {items.map((n) => (
          <div key={n.key} className={`notice ${n.kind}`}>
            <Icon name={n.kind === 'ok' ? 'check' : 'alert'} size={18} />
            <span>{n.text}</span>
            <button className="icon-btn" aria-label="Kapat" onClick={() => remove(n.key)}>×</button>
          </div>
        ))}
      </div>
    </NotifyContext.Provider>
  )
}

export function useNotify() {
  return useContext(NotifyContext)
}
