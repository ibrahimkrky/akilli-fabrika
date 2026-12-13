import React from 'react'
import { Link } from 'react-router-dom'
import { SEVERITY, STATUS, num, pct } from '../format.js'
import { useAlarms } from '../alarms.jsx'
import { Icon } from './icons.jsx'
import { useNotify } from '../notify.jsx'

// Tasarımdaki dört vurgu rengi; sıralı öğelerde (tablo satırları, kutucuklar) dönerek kullanılır
export const PALETTE = ['var(--accent)', 'var(--warn)', 'var(--maint)', 'var(--pink)']
export const paletteAt = (i) => PALETTE[i % PALETTE.length]

/** OEE için renk: %85 ve üstü iyi, %60–85 orta, altı zayıf. */
export function oeeColor(v) {
  if (v == null) return 'var(--off)'
  return v >= 0.85 ? 'var(--accent)' : v >= 0.6 ? 'var(--warn)' : 'var(--bad)'
}

/** Özet kutucuğu: renkli simge, değer, etiket ve renkli alt satır. */
export function Kpi({ label, value, unit, sub, tone, icon, color }) {
  return (
    <div className={`kpi ${tone || ''}`} style={color ? { '--c': color } : undefined}>
      {icon && <div className="kpi-icon"><Icon name={icon} size={20} /></div>}
      <div className="kpi-value">
        {value}
        {unit && <span className="kpi-unit">{unit}</span>}
      </div>
      <div className="kpi-label">{label}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  )
}

/** Başlıklı özet kartı; içindeki Kpi kutucukları koyu zeminde durur. */
export function KpiGroup({ title, sub, right, children, className = '' }) {
  return (
    <Card title={title} sub={sub} right={right} className={`kpi-group ${className}`}>
      <div className="kpis">{children}</div>
    </Card>
  )
}

/** Yarım daire gösterge (0–1). */
export function Gauge({ value, color = 'var(--accent)', label }) {
  const v = value == null ? 0 : Math.max(0, Math.min(1, value))
  const r = 80
  const len = Math.PI * r
  return (
    <div className="gauge">
      <svg viewBox="0 0 200 112" role="img" aria-label={label || pct(value)}>
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="var(--grid)" strokeWidth="22" />
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke={color} strokeWidth="22"
              strokeDasharray={`${len * v} ${len}`} />
      </svg>
      <div className="gauge-value">{value == null ? '–' : pct(value, 0)}</div>
    </div>
  )
}

/** İnce yatay pay çubuğu (tablolarda). */
export function ShareBar({ value, color = 'var(--accent)' }) {
  return (
    <div className="share-bar">
      <div style={{ width: `${Math.max(0, Math.min(1, value ?? 0)) * 100}%`, background: color }} />
    </div>
  )
}

/** Çerçeveli, renkli yüzde etiketi. */
export function PctPill({ value, color = 'var(--accent)', digits = 0 }) {
  return <span className="pct-pill" style={{ '--c': color }}>{value == null ? '–' : pct(value, digits)}</span>
}

export const rank = (i) => String(i + 1).padStart(2, '0')

export function Tabs({ items, value, onChange }) {
  return (
    <div className="tabs">
      {items.map((i) => (
        <button key={i.key} className={i.key === value ? 'active' : ''} onClick={() => onChange(i.key)}>{i.label}</button>
      ))}
    </div>
  )
}

/** Grafik renk geçişi tanımı (alan grafiklerinin dolgusu). Recharts yalnızca doğrudan
 *  verilen <defs> öğesini çizdiği için bileşen olarak değil, işlev olarak çağrılır. */
export function areaGradient(id, color = 'var(--accent)') {
  return (
    <defs key={id}>
      <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stopColor={color} stopOpacity={0.45} />
        <stop offset="100%" stopColor={color} stopOpacity={0.02} />
      </linearGradient>
    </defs>
  )
}

export function StatusBadge({ status }) {
  const s = STATUS[status] || { label: status || 'Veri yok', color: 'var(--off)' }
  return (
    <span className="badge" style={{ '--c': s.color }}>
      <span className="badge-dot" />
      {s.label}
    </span>
  )
}

/** API'den gelen makine satırını canlı ölçümlerle birleştirir. */
export function mergeLive(machine, live) {
  const e = live.energy[machine.id]
  const p = live.production[machine.id]
  return {
    ...machine,
    status: p?.durum ?? machine.status,
    active_power: e?.guc_kw ?? machine.active_power,
    power_factor: e ? e.guc_faktoru : machine.power_factor,
    good_parts: p?.adet_iyi ?? machine.good_parts,
    scrap_parts: p?.adet_fire ?? machine.scrap_parts,
    cycle_time: p?.cevrim_s ?? machine.cycle_time,
  }
}

export function MachineCard({ m, anomaly }) {
  const status = m.is_production ? m.status : (m.active_power > 0 ? 'calisiyor' : 'kapali')
  const load = m.active_power != null ? m.active_power / m.nominal_kw : null
  const alarm = useAlarms().byMachine[m.id]
  return (
    <Link to={`/makine/${m.id}`} className="machine" style={{ '--c': (STATUS[status] || STATUS.kapali).color }}>
      <div className="machine-head">
        <div>
          <div className="machine-code">{m.id}</div>
          <div className="machine-name">{m.name}</div>
        </div>
        <StatusBadge status={status} />
      </div>
      {alarm && (
        <div className="machine-alarm" style={{ '--c': SEVERITY[alarm].color }}>
          ⚠ {SEVERITY[alarm].label} alarm
        </div>
      )}
      {anomaly?.flagged && (
        <div className="machine-anomaly" title={`Son dakikanın gücü, bu makinenin aynı durumdaki son 2 saatinden belirgin biçimde farklı (skor ${num(anomaly.score, 1)})`}>
          ◆ Olağan dışı güç
        </div>
      )}
      <div className="machine-power">
        {num(m.active_power, 1)} <span>kW</span>
      </div>
      <div className="loadbar" title="Nominal güce oran">
        <div style={{ width: `${Math.min(100, (load || 0) * 100)}%` }} className={load > 1.05 ? 'over' : ''} />
      </div>
      <div className="machine-meta">
        <span>Nominal {num(m.nominal_kw, 1)} kW</span>
        <span title="Güç faktörü">GF {num(m.power_factor, 2)}</span>
      </div>
      {m.is_production && (
        <div className="machine-meta">
          <span>İyi {num(m.good_parts, 0)} · Fire {num(m.scrap_parts, 0)}</span>
          <span>OEE <b>{pct(m.oee, 0)}</b></span>
        </div>
      )}
    </Link>
  )
}

export function Card({ title, sub, right, children, className = '' }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <header className="card-head">
          <div>
            <h2>{title}</h2>
            {sub && <div className="card-sub">{sub}</div>}
          </div>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

export function Bar({ value, label, color = 'var(--accent)' }) {
  return (
    <div className="hbar">
      <div className="hbar-label">{label}</div>
      <ShareBar value={value} color={color} />
      <PctPill value={value} color={color} digits={1} />
    </div>
  )
}

const FOCUSABLE = 'input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [href]'

/** Pencere: Esc ile kapanır, açılınca ilk alana odaklanır, Tab odağı pencere içinde tutar,
 *  kapanınca odak açan düğmeye döner ve arkadaki sayfa kaymaz. */
export function Modal({ title, onClose, children, footer }) {
  const ref = React.useRef(null)
  const closeRef = React.useRef(onClose)
  closeRef.current = onClose
  React.useEffect(() => {
    const opener = document.activeElement
    const box = ref.current
    const within = (sel) => FOCUSABLE.split(', ').map((f) => `${sel} ${f}`).join(', ')
    const first = box.querySelector(within('.modal-body')) || box.querySelector(within('.modal-foot')) || box
    first.focus()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        closeRef.current()
      } else if (e.key === 'Tab') {
        const items = [...box.querySelectorAll(FOCUSABLE)]
        if (!items.length) return
        const [a, z] = [items[0], items[items.length - 1]]
        if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus() }
        else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus() }
      }
    }
    box.addEventListener('keydown', onKey)
    return () => {
      box.removeEventListener('keydown', onKey)
      document.body.style.overflow = overflow
      opener?.focus?.()
    }
  }, [])
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} ref={ref} tabIndex={-1}>
        <header className="modal-head">
          <h3>{title}</h3>
          <button className="icon-btn" onClick={onClose} aria-label="Kapat">×</button>
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer className="modal-foot">{footer}</footer>}
      </div>
    </div>
  )
}

export function Field({ label, hint, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small className="muted">{hint}</small>}
    </label>
  )
}

/** Onay penceresi: geri alınabilir ama etkisi büyük işlemler için (pasifleştirme vb.). */
export function Confirm({ title, message, confirmLabel, danger, onConfirm, onClose, done }) {
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  const notify = useNotify()
  async function go() {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      if (done) notify.ok(done)
      onClose()
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }
  return (
    <Modal title={title} onClose={onClose} footer={
      <>
        <button className="btn" onClick={onClose}>Vazgeç</button>
        <button className={`btn ${danger ? 'danger' : 'primary'}`} onClick={go} disabled={busy}>{busy ? 'İşleniyor…' : confirmLabel}</button>
      </>
    }>
      <p>{message}</p>
      {error && <div className="form-error">{error}</div>}
    </Modal>
  )
}
