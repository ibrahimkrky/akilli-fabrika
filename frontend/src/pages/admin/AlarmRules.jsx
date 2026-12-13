import { useState } from 'react'
import { putJson, useApi } from '../../api.js'
import { SeverityPill, useAlarms } from '../../alarms.jsx'
import { Field, Modal } from '../../components/ui.jsx'
import { useNotify } from '../../notify.jsx'
import { duration, num } from '../../format.js'

/** Kural türüne göre koşul metni (Rapor Tablo 3.10) */
function condition(r) {
  if (r.kind === 'oran') {
    return `Güç, nominal gücün %${num(r.open_threshold * 100, 0)} düzeyini aşarsa · %${num(r.close_threshold * 100, 0)} altına inince kapanır`
  }
  if (r.kind === 'guc_faktoru') {
    return `Çalışırken güç faktörü ${num(r.open_threshold, 2)} altına düşerse · ${num(r.close_threshold, 2)} ve üstüne çıkınca kapanır`
  }
  return { 'AR-02': 'Makine arızaya geçerse', 'AR-04': 'Makine vardiya içinde beklemede kalırsa', 'AR-05': 'Makineden mesaj gelmezse' }[r.id] || r.description
}

function RuleForm({ rule, onClose, onSaved }) {
  const pctRule = rule.kind === 'oran'
  // Güç oranı formda yüzde olarak girilir (115 = %115)
  const toForm = (v) => (v == null ? '' : pctRule ? String(Math.round(v * 1000) / 10) : String(v))
  const [f, setF] = useState({
    severity: rule.severity,
    open: toForm(rule.open_threshold),
    close: toForm(rule.close_threshold),
    duration_s: String(rule.duration_s),
    enabled: rule.enabled,
  })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const fromForm = (v) => (v === '' ? null : pctRule ? Number(v) / 100 : Number(v))

  async function save(e) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const body = { severity: f.severity, duration_s: Number(f.duration_s), enabled: f.enabled }
      if (rule.kind !== 'durum') Object.assign(body, { open_threshold: fromForm(f.open), close_threshold: fromForm(f.close) })
      await putJson(`/api/v1/alarms/rules/${rule.id}`, body)
      onSaved()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const unit = pctRule ? '% (nominal güce oran)' : ''
  return (
    <Modal title={`${rule.id} ${rule.name}`} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="rule-form" disabled={busy}>Kaydet</button>
      </>
    }>
      <form id="rule-form" className="form-grid" onSubmit={save}>
        {rule.kind !== 'durum' && (
          <>
            <Field label={`Açılma eşiği ${unit}`} hint={pctRule ? 'Güç, nominal gücün bu yüzdesini aşınca alarm açılır' : 'Güç faktörü bu değerin altına düşünce alarm açılır'}>
              <input type="number" step="any" value={f.open} onChange={(e) => setF({ ...f, open: e.target.value })} required />
            </Field>
            <Field label={`Kapanma eşiği ${unit}`} hint="Alarm bu değere dönünce kapanır. Açılma eşiğinden biraz farklı tutulur; böylece değer sınırda gezinirken alarm sürekli açılıp kapanmaz">
              <input type="number" step="any" value={f.close} onChange={(e) => setF({ ...f, close: e.target.value })} required />
            </Field>
          </>
        )}
        <Field label="Süre (sn)" hint={`Koşul bu kadar kesintisiz sürünce alarm açılır (${duration(Number(f.duration_s) || 0)})`}>
          <input type="number" min="0" step="1" value={f.duration_s} onChange={(e) => setF({ ...f, duration_s: e.target.value })} required />
        </Field>
        <Field label="Önem" hint="Kritik alarmlar e-postayla bildirilir">
          <select value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })}>
            <option value="bilgi">Bilgi</option>
            <option value="uyari">Uyarı</option>
            <option value="kritik">Kritik</option>
          </select>
        </Field>
        <label className="check span2">
          <input type="checkbox" checked={f.enabled} onChange={(e) => setF({ ...f, enabled: e.target.checked })} />
          Kural etkin (devre dışı bırakılırsa açık alarmları kapanır)
        </label>
        {error && <div className="form-error span2">{error}</div>}
      </form>
    </Modal>
  )
}

export default function AlarmRules() {
  const { data, error, reload } = useApi('/api/v1/alarms/rules')
  const { reload: reloadAlarms } = useAlarms()
  const notify = useNotify()
  const [editing, setEditing] = useState(null)
  return (
    <>
      <div className="toolbar">
        <span className="muted small">
          Eşikleri makine mühendisiyle birlikte belirleyin. Değişiklik birkaç saniye içinde uygulanır ve
          değişiklik kaydına yazılır.
        </span>
      </div>
      {error && <div className="form-error">{error}</div>}
      <table className="table">
        <thead>
          <tr><th>Kod</th><th>Kural</th><th>Koşul</th><th className="r">Süre</th><th>Önem</th><th>Durum</th><th /></tr>
        </thead>
        <tbody>
          {(data || []).map((r) => (
            <tr key={r.id} className={r.enabled ? '' : 'inactive'}>
              <td><b>{r.id}</b></td>
              <td>{r.name}</td>
              <td>{condition(r)}</td>
              <td className="r">{r.duration_s ? duration(r.duration_s) : 'Anında'}</td>
              <td><SeverityPill severity={r.severity} /></td>
              <td><span className={`pill ${r.enabled ? 'on' : 'off'}`}>{r.enabled ? 'Etkin' : 'Devre dışı'}</span></td>
              <td className="actions"><button className="link" onClick={() => setEditing(r)}>Düzenle</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing && (
        <RuleForm rule={editing} onClose={() => setEditing(null)}
                  onSaved={() => { setEditing(null); reload(); notify.ok(`${editing.id} kuralı kaydedildi`); setTimeout(reloadAlarms, 6000) }} />
      )}
    </>
  )
}
