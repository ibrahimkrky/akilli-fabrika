import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useApi } from '../api.js'
import { useAuth } from '../auth.jsx'
import { SeverityPill, useAlarms } from '../alarms.jsx'
import { Card } from '../components/ui.jsx'
import { dateTime, duration } from '../format.js'

const RANGES = { '24': '24 saat', '168': '7 gün', '720': '30 gün' }

/** Açık alarmın süresi her saniye ilerlesin */
function useNow(ms = 1000) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(id)
  }, [ms])
  return now
}

function AckButton({ alarm }) {
  const { can } = useAuth()
  const { ack } = useAlarms()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  if (alarm.acked_at) {
    return <span className="small muted" title={dateTime(alarm.acked_at)}>Onaylayan: {alarm.acked_by_name || '–'}</span>
  }
  if (!can('alarm_onayla')) return <span className="small muted">Onaylanmadı</span>
  return (
    <>
      <button className="btn small-btn" disabled={busy} onClick={async () => {
        setBusy(true)
        setError(null)
        try {
          await ack(alarm.id)
        } catch (e) {
          setError(e.message)
        } finally {
          setBusy(false)
        }
      }}>Onayla</button>
      {error && <div className="small error">{error}</div>}
    </>
  )
}

function Detail({ a }) {
  return (
    <>
      <div>{a.message}</div>
      {a.close_reason && <div className="small muted">Kapanış: {a.close_reason}</div>}
      {a.severity === 'kritik' && (
        <div className="small muted">
          {a.notified_at ? 'E-posta gönderildi' : a.notify_error ? <span className="error" title={a.notify_error}>E-posta gönderilemedi</span> : 'E-posta bekliyor'}
        </div>
      )}
    </>
  )
}

function OpenAlarms() {
  const { open } = useAlarms()
  const now = useNow()
  if (!open.length) {
    return <p className="empty">Açık alarm yok. Tüm makineler kural sınırları içinde çalışıyor.</p>
  }
  return (
    <table className="table alarms cards">
      <thead>
        <tr><th>Önem</th><th>Kural</th><th>Makine</th><th>Açıldı</th><th className="r">Süre</th><th>Ayrıntı</th><th>Onay</th></tr>
      </thead>
      <tbody>
        {open.map((a) => (
          <tr key={a.id} className={a.acked_at ? 'acked' : 'unacked'}>
            <td><SeverityPill severity={a.severity} /></td>
            <td><b>{a.rule_id}</b> {a.rule_name}</td>
            <td className="full"><Link to={`/makine/${a.machine_id}`}><b>{a.machine_id}</b></Link> <span className="muted">{a.machine_name}</span></td>
            <td data-label="Açıldı">{dateTime(a.opened_at)}</td>
            <td className="r" data-label="Süre">{duration((now - Date.parse(a.opened_at)) / 1000)}</td>
            <td className="full"><Detail a={a} /></td>
            <td className="full"><AckButton alarm={a} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function History() {
  const { version, rules } = useAlarms()
  const { data: machines } = useApi('/api/v1/machines')
  const [f, setF] = useState({ hours: '24', machine: '', rule: '', unacked: false })
  const path = useMemo(() => {
    const to = new Date()
    const from = new Date(to - Number(f.hours) * 3600e3)
    const q = new URLSearchParams({ durum: 'gecmis', from: from.toISOString(), to: to.toISOString(), limit: '500' })
    if (f.machine) q.set('machine_id', f.machine)
    if (f.rule) q.set('rule_id', f.rule)
    if (f.unacked) q.set('onaylanmamis', 'true')
    return `/api/v1/alarms?${q}`
    // version: yeni olayda liste yenilensin
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [f, version])
  const { data, error } = useApi(path)

  return (
    <>
      <div className="toolbar">
        <div className="filters">
          <select value={f.hours} onChange={(e) => setF({ ...f, hours: e.target.value })} aria-label="Zaman aralığı">
            {Object.entries(RANGES).map(([v, l]) => <option key={v} value={v}>Son {l}</option>)}
          </select>
          <select value={f.machine} onChange={(e) => setF({ ...f, machine: e.target.value })} aria-label="Makine">
            <option value="">Tüm makineler</option>
            {(machines || []).map((m) => <option key={m.id} value={m.id}>{m.id} {m.name}</option>)}
          </select>
          <select value={f.rule} onChange={(e) => setF({ ...f, rule: e.target.value })} aria-label="Kural">
            <option value="">Tüm kurallar</option>
            {Object.values(rules).map((r) => <option key={r.id} value={r.id}>{r.id} {r.name}</option>)}
          </select>
          <label className="check">
            <input type="checkbox" checked={f.unacked} onChange={(e) => setF({ ...f, unacked: e.target.checked })} />
            Yalnızca onaylanmamış
          </label>
        </div>
        <span className="muted small">{data ? `${data.length} kayıt` : ''}</span>
      </div>
      {error && <div className="form-error">{error}</div>}
      {data && !data.length && <p className="empty">Bu aralıkta kapanmış alarm yok.</p>}
      {data?.length > 0 && (
        <table className="table alarms cards">
          <thead>
            <tr><th>Önem</th><th>Kural</th><th>Makine</th><th>Açıldı</th><th>Kapandı</th><th className="r">Süre</th><th>Ayrıntı</th><th>Onay</th></tr>
          </thead>
          <tbody>
            {data.map((a) => (
              <tr key={a.id}>
                <td><SeverityPill severity={a.severity} /></td>
                <td><b>{a.rule_id}</b> {a.rule_name}</td>
                <td className="full"><Link to={`/makine/${a.machine_id}`}><b>{a.machine_id}</b></Link></td>
                <td data-label="Açıldı">{dateTime(a.opened_at)}</td>
                <td data-label="Kapandı">{dateTime(a.closed_at)}</td>
                <td className="r" data-label="Süre">{duration(a.duration_s)}</td>
                <td className="full"><Detail a={a} /></td>
                <td className="full"><AckButton alarm={a} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

export default function Alarms() {
  const { counts } = useAlarms()
  const [tab, setTab] = useState('acik')
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Alarmlar</h1>
          <span className="muted">
            {counts.open} açık · {counts.unacked} onaylanmamış · {counts.kritik} kritik
          </span>
        </div>
        <div className="tabs">
          <button className={tab === 'acik' ? 'active' : ''} onClick={() => setTab('acik')}>Açık ({counts.open})</button>
          <button className={tab === 'gecmis' ? 'active' : ''} onClick={() => setTab('gecmis')}>Geçmiş</button>
        </div>
      </div>
      <Card>{tab === 'acik' ? <OpenAlarms /> : <History />}</Card>
      <p className="muted small">
        Alarm koşulu sona erince kapanır; onaylamak alarmı kapatmaz, sorumlunun alarmı gördüğünü kaydeder.
        Kapanmış ama onaylanmamış alarmlar Geçmiş sekmesinde onaylanabilir. Kritik alarmlar e-postayla da bildirilir.
      </p>
    </div>
  )
}
