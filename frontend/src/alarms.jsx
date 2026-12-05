import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { getJson, postJson } from './api.js'
import { onAlarmEvent } from './live.js'
import { SEVERITY } from './format.js'

/**
 * Açık alarmlar: tüm sayfalar (kenar çubuğu rozeti, genel bakış, makine kartları) aynı listeyi kullanır.
 * Liste canlı alarm olaylarıyla (WebSocket) hemen, ayrıca 30 sn'de bir yedek olarak yenilenir.
 */
const EMPTY = { open: [], rules: {}, byMachine: {}, counts: { open: 0, unacked: 0, kritik: 0 }, version: 0 }
const AlarmContext = createContext({ ...EMPTY, ack: async () => {}, reload: () => {} })
const TOAST_MS = { kritik: 20000, uyari: 10000, bilgi: 8000 }

export function AlarmProvider({ children }) {
  const [open, setOpen] = useState([])
  const [rules, setRules] = useState({})
  const [version, setVersion] = useState(0)     // geçmiş listeleri de yenilensin diye
  const [toasts, setToasts] = useState([])
  const timer = useRef(null)

  const reload = useCallback(async () => {
    try {
      setOpen(await getJson('/api/v1/alarms?durum=acik'))
      setVersion((v) => v + 1)
    } catch {
      /* bir sonraki olayda / periyotta yeniden denenir */
    }
  }, [])

  useEffect(() => {
    reload()
    getJson('/api/v1/alarms/rules')
      .then((rows) => setRules(Object.fromEntries(rows.map((r) => [r.id, r]))))
      .catch(() => {})
    const id = setInterval(reload, 30000)
    const off = onAlarmEvent((ev) => {
      // Aynı anda gelen olaylar tek istekle yenilenir
      clearTimeout(timer.current)
      timer.current = setTimeout(reload, 250)
      if (ev.olay === 'acildi') {
        const key = `${ev.id}-${Date.now()}`
        setToasts((t) => [...t.slice(-4), { key, ...ev }])
        setTimeout(() => setToasts((t) => t.filter((x) => x.key !== key)), TOAST_MS[ev.onem] || 10000)
      }
    })
    return () => {
      clearInterval(id)
      clearTimeout(timer.current)
      off()
    }
  }, [reload])

  const ack = useCallback(async (id) => {
    await postJson(`/api/v1/alarms/${id}/ack`)
    await reload()
  }, [reload])

  const value = useMemo(() => {
    const byMachine = {}
    for (const a of open) {
      const cur = byMachine[a.machine_id]
      if (!cur || SEVERITY[a.severity].rank < SEVERITY[cur].rank) byMachine[a.machine_id] = a.severity
    }
    const counts = {
      open: open.length,
      unacked: open.filter((a) => !a.acked_at).length,
      kritik: open.filter((a) => a.severity === 'kritik').length,
    }
    return { open, rules, byMachine, counts, version, ack, reload }
  }, [open, rules, version, ack, reload])

  return (
    <AlarmContext.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.key} className="toast" style={{ '--c': SEVERITY[t.onem]?.color }}>
            <button className="icon-btn" aria-label="Kapat"
                    onClick={() => setToasts((all) => all.filter((x) => x.key !== t.key))}>×</button>
            <div className="toast-title">
              <SeverityPill severity={t.onem} /> {t.kural} {rules[t.kural]?.name} · <b>{t.makine}</b>
            </div>
            <div className="toast-body">{t.mesaj}</div>
            <Link to="/alarmlar" className="link small">Alarmlara git</Link>
          </div>
        ))}
      </div>
    </AlarmContext.Provider>
  )
}

export function useAlarms() {
  return useContext(AlarmContext)
}

export function SeverityPill({ severity }) {
  const s = SEVERITY[severity] || { label: severity, color: 'var(--off)' }
  return (
    <span className="badge" style={{ '--c': s.color }}>
      <span className="badge-dot" />
      {s.label}
    </span>
  )
}
