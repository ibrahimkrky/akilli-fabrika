import React from 'react'
import { Link } from 'react-router-dom'
import { SEVERITY, STATUS, num, pct } from '../format.js'
import { useAlarms } from '../alarms.jsx'

export function Kpi({ label, value, unit, sub, tone }) {
  return (
    <div className={`kpi ${tone || ''}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">
        {value}
        {unit && <span className="kpi-unit">{unit}</span>}
      </div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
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
        <span>cos φ {num(m.power_factor, 2)}</span>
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

export function Card({ title, right, children, className = '' }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <header className="card-head">
          <h2>{title}</h2>
          {right}
        </header>
      )}
      {children}
    </section>
  )
}

export function Bar({ value, label }) {
  return (
    <div className="hbar">
      <div className="hbar-label">{label}</div>
      <div className="hbar-track">
        <div className="hbar-fill" style={{ width: `${Math.max(0, Math.min(1, value ?? 0)) * 100}%` }} />
      </div>
      <div className="hbar-value">{pct(value)}</div>
    </div>
  )
}

export function Modal({ title, onClose, children, footer }) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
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
export function Confirm({ title, message, confirmLabel, danger, onConfirm, onClose }) {
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState(null)
  async function go() {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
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
        <button className={`btn ${danger ? 'danger' : 'primary'}`} onClick={go} disabled={busy}>{confirmLabel}</button>
      </>
    }>
      <p>{message}</p>
      {error && <div className="form-error">{error}</div>}
    </Modal>
  )
}
