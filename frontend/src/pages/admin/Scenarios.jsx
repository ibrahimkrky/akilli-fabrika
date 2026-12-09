import { useState } from 'react'
import { postJson, useApi } from '../../api.js'
import { Confirm } from '../../components/ui.jsx'

const NAMES = {
  asiri_yuk: 'Aşırı yük', ariza: 'Arıza', dusuk_guc_faktoru: 'Düşük güç faktörü', uzun_bekleme: 'Uzun bekleme',
  veri_kaybi: 'Veri kaybı', bakim: 'Planlı bakım', bozuk_mesaj: 'Bozuk mesaj', normal: 'Normale dön',
}

function durationText(s) {
  if (s == null) return ''
  if (s < 60) return `${s} sn`
  const m = Math.floor(s / 60)
  const r = s % 60
  return r ? `${m} dk ${r} sn` : `${m} dk`
}

export default function Scenarios({ canRun }) {
  const { data, error, reload } = useApi('/api/v1/scenarios', 3000)
  const { data: machines } = useApi('/api/v1/machines')
  const [machine, setMachine] = useState('')
  const [minutes, setMinutes] = useState({})          // senaryo -> dakika (boş: varsayılan)
  const [pending, setPending] = useState(null)        // onay bekleyen senaryo
  const [message, setMessage] = useState(null)
  const [failure, setFailure] = useState(null)

  async function run(s) {
    setFailure(null)
    const m = minutes[s.id]
    try {
      const r = await postJson('/api/v1/scenarios', {
        senaryo: s.id, makine: machine || null, sure_s: m ? Math.round(Number(String(m).replace(',', '.')) * 60) : null,
      })
      setMessage(`${s.name} gönderildi: ${machine || 'tüm makineler'}${r.duration_s ? `, ${durationText(r.duration_s)}` : ''}`)
      setTimeout(reload, 1200)
    } catch (err) {
      setFailure(err.message)
    }
  }

  // Tüm makinelerde alarm üreten senaryo onayla başlatılır (onlarca alarm ve e-posta)
  const start = (s) => (!machine && s.alarm ? setPending(s) : run(s))
  const sim = data?.simulator

  return (
    <>
      <div className="toolbar">
        <span className="muted small">
          Senaryolar simülatörde makinenin davranışını değiştirir (Rapor Tablo 3.8). Alarm kuralları, e-posta ve OEE gerçek
          veride olduğu gibi tepki verir.
        </span>
        <span className={`pill ${sim?.connected ? 'on' : 'off'}`}>
          {sim ? (sim.connected ? 'Simülatör bağlı' : 'Simülatörden durum gelmiyor') : '…'}
        </span>
      </div>
      {error && <div className="form-error">{error}</div>}

      {canRun && (
        <div className="report-form">
          <label className="field">
            <span>Makine</span>
            <select value={machine} onChange={(e) => setMachine(e.target.value)} aria-label="Senaryonun uygulanacağı makine">
              <option value="">Tüm makineler</option>
              {(machines || []).map((m) => <option key={m.id} value={m.id}>{m.id} · {m.name}</option>)}
            </select>
          </label>
        </div>
      )}
      {message && <div className="form-ok" role="status">{message}</div>}
      {failure && <div className="form-error" role="alert">{failure}</div>}

      <div className="scenario-grid">
        {(data?.scenarios || []).map((s) => (
          <div key={s.id} className="scenario-card">
            <div className="scenario-head">
              <b>{s.name}</b>
              {s.alarm && <span className="pill on">{s.alarm}</span>}
            </div>
            <p className="muted small">{s.description}</p>
            {canRun && (
              <div className="scenario-actions">
                {s.max_s > 0 && (
                  <label className="small">
                    Süre (dk)
                    <input inputMode="decimal" value={minutes[s.id] ?? ''} placeholder={String(+(s.default_s / 60).toFixed(1)).replace('.', ',')}
                           onChange={(e) => setMinutes({ ...minutes, [s.id]: e.target.value })} aria-label={`${s.name} süresi (dakika)`} />
                  </label>
                )}
                <button className={`btn ${s.id === 'normal' ? '' : 'primary'}`} onClick={() => start(s)} aria-label={`${s.name} başlat`}>
                  {s.id === 'normal' ? 'Uygula' : 'Başlat'}
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
      {!canRun && <p className="muted small">Senaryoları makine mühendisi ve sistem yöneticisi başlatabilir.</p>}

      <h2 className="section-title">Süren senaryolar</h2>
      {data && !data.active.length && <p className="empty">Süren senaryo yok.</p>}
      {data?.active.length > 0 && (
        <table className="table compact">
          <thead><tr><th>Makine</th><th>Senaryo</th><th className="r">Kalan</th><th>Bitiş</th></tr></thead>
          <tbody>
            {data.active.map((a) => (
              <tr key={`${a.makine}-${a.senaryo}`}>
                <td>{a.makine}</td><td>{NAMES[a.senaryo] || a.senaryo}</td>
                <td className="r">{durationText(a.kalan_s)}</td>
                <td>{new Date(a.bitis).toLocaleTimeString('tr-TR')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h2 className="section-title">Son başlatılanlar</h2>
      {data && !data.history.length && <p className="empty">Henüz arayüzden senaryo başlatılmadı.</p>}
      {data?.history.length > 0 && (
        <table className="table compact">
          <thead><tr><th>Zaman</th><th>Senaryo</th><th>Makine</th><th className="r">Süre</th><th>Başlatan</th></tr></thead>
          <tbody>
            {data.history.map((h, i) => (
              <tr key={i}>
                <td>{new Date(h.time).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'medium' })}</td>
                <td>{NAMES[h.entity_id] || h.entity_id}</td>
                <td>{h.after?.makine}</td>
                <td className="r">{h.after?.sure_s ? durationText(h.after.sure_s) : '–'}</td>
                <td>{h.user_name}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {pending && (
        <Confirm title={`${pending.name}: tüm makineler`} danger confirmLabel="Tümünde başlat"
                 message={`${pending.name} senaryosu tüm etkin makinelerde başlatılsın mı? Her makine için ${pending.alarm} alarmı açılır; kritik alarmlar e-posta gönderir.`}
                 onClose={() => setPending(null)}
                 onConfirm={async () => { const s = pending; setPending(null); await run(s) }} />
      )}
    </>
  )
}
