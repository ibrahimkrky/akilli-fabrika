import { useMemo, useState } from 'react'
import { delJson, postJson, putJson, useApi } from '../../api.js'
import { num } from '../../format.js'
import { Confirm, Field, Modal } from '../../components/ui.jsx'
import { useNotify } from '../../notify.jsx'

const EMPTY = { id: '', name: '', line_id: '', nominal_kw: '', idle_ratio: 30, ideal_cycle_s: '', line_order: '' }

function MachineForm({ machine, lines, onClose, onSaved }) {
  const creating = !machine
  const [f, setF] = useState(() => machine
    ? { ...machine, idle_ratio: Math.round(machine.idle_ratio * 100), ideal_cycle_s: machine.ideal_cycle_s ?? '', line_order: machine.line_order ?? '' }
    : { ...EMPTY, line_id: lines.find((l) => l.is_active && l.is_production)?.id || '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  const line = lines.find((l) => l.id === f.line_id)
  const production = line?.is_production ?? true
  // Mevcut makinenin türü değiştirilemez: yalnızca aynı türdeki hatlar listelenir
  const lineChoices = lines.filter((l) => l.is_active && (creating || l.is_production === machine.is_production))
  const cycleChanged = !creating && production && Number(f.ideal_cycle_s) !== machine.ideal_cycle_s

  async function save(e) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    const body = {
      name: f.name,
      line_id: f.line_id,
      nominal_kw: Number(f.nominal_kw),
      idle_ratio: Number(f.idle_ratio) / 100,
      ideal_cycle_s: production && f.ideal_cycle_s !== '' ? Number(f.ideal_cycle_s) : null,
      line_order: production && f.line_order !== '' ? Number(f.line_order) : null,
    }
    try {
      if (creating) await postJson('/api/v1/admin/machines', { ...body, id: f.id.trim().toUpperCase() })
      else await putJson(`/api/v1/admin/machines/${machine.id}`, body)
      onSaved()
      onClose()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <Modal title={creating ? 'Yeni makine' : `${machine.id} düzenle`} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="machine-form" disabled={busy}>{creating ? 'Ekle' : 'Kaydet'}</button>
      </>
    }>
      <form id="machine-form" className="form-grid" onSubmit={save}>
        <Field label="Makine kodu" hint={creating ? 'Ör. PRS-02. MQTT konusu: fabrika/{hat}/prs02/...' : 'Kod değiştirilemez'}>
          <input value={f.id} onChange={set('id')} disabled={!creating} required pattern="[A-Za-z]{2,5}-[0-9]{2,3}" placeholder="PRS-02" />
        </Field>
        <Field label="Makine adı">
          <input value={f.name} onChange={set('name')} required minLength={2} maxLength={100} placeholder="Hidrolik pres" />
        </Field>
        <Field label="Hat">
          <select value={f.line_id} onChange={set('line_id')} required>
            {lineChoices.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        </Field>
        <Field label="Nominal güç (kW)">
          <input type="number" step="0.1" min="0.1" max="5000" value={f.nominal_kw} onChange={set('nominal_kw')} required />
        </Field>
        <Field label="Boşta güç oranı (%)" hint="Beklemedeki güç / nominal güç (rapor varsayımı %30)">
          <input type="number" step="1" min="0" max="90" value={f.idle_ratio} onChange={set('idle_ratio')} required />
        </Field>
        {production ? (
          <>
            <Field label="İdeal çevrim süresi (sn)" hint="OEE performans hesabında kullanılır">
              <input type="number" step="0.1" min="0.1" value={f.ideal_cycle_s} onChange={set('ideal_cycle_s')} required />
            </Field>
            <Field label="Hat içindeki sıra" hint="Boş bırakılırsa sona eklenir. En büyük sıra hattın çıkışıdır (kWh/adet).">
              <input type="number" min="1" max="999" value={f.line_order} onChange={set('line_order')} />
            </Field>
          </>
        ) : (
          <p className="muted small span2">Yardımcı sistemler üretim yapmaz: OEE kapsamı dışındadır, enerjisi ayrı kalem olarak raporlanır.</p>
        )}
        {cycleChanged && (
          <div className="form-warn span2">
            İdeal çevrim süresinin değişmesi güncel vardiyanın OEE değerini geriye dönük olarak etkiler. Değişiklik, değişiklik kaydına yazılır.
          </div>
        )}
        {error && <div className="form-error span2">{error}</div>}
      </form>
    </Modal>
  )
}

export default function Machines({ canEdit }) {
  const { data: machines, reload } = useApi('/api/v1/admin/machines')
  const notify = useNotify()
  const activate = (m) => postJson(`/api/v1/admin/machines/${m.id}/activate`)
    .then(() => { reload(); notify.ok(`${m.id} yeniden etkinleştirildi`) })
    .catch((e) => notify.error(`${m.id} etkinleştirilemedi: ${e.message}`))
  const { data: lines } = useApi('/api/v1/admin/lines')
  const [editing, setEditing] = useState(null)      // null | 'new' | makine
  const [confirm, setConfirm] = useState(null)
  const [purging, setPurging] = useState(null)
  const [showInactive, setShowInactive] = useState(false)
  const lineName = useMemo(() => Object.fromEntries((lines || []).map((l) => [l.id, l.name])), [lines])
  const rows = (machines || []).filter((m) => showInactive || m.is_active)
  const inactiveCount = (machines || []).filter((m) => !m.is_active).length

  return (
    <>
      <div className="toolbar">
        <label className="check">
          <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />
          Pasif makineleri göster ({inactiveCount})
        </label>
        {canEdit && <button className="btn primary" onClick={() => setEditing('new')} disabled={!lines}>+ Yeni makine</button>}
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Kod</th><th>Ad</th><th>Hat</th><th className="r">Sıra</th><th className="r">Nominal</th>
            <th className="r">Boşta</th><th className="r">İdeal çevrim</th><th>Durum</th><th />
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => (
            <tr key={m.id} className={m.is_active ? '' : 'inactive'}>
              <td><b>{m.id}</b></td>
              <td>{m.name}</td>
              <td>{lineName[m.line_id] || m.line_id}</td>
              <td className="r">{m.line_order ?? '–'}</td>
              <td className="r">{num(m.nominal_kw, 1)} kW</td>
              <td className="r">%{num(m.idle_ratio * 100, 0)}</td>
              <td className="r">{m.ideal_cycle_s ? `${num(m.ideal_cycle_s, 1)} sn` : '–'}</td>
              <td><span className={`pill ${m.is_active ? 'on' : 'off'}`}>{m.is_active ? 'Etkin' : 'Pasif'}</span></td>
              <td className="r actions">
                {canEdit && m.is_active && <button className="link" onClick={() => setEditing(m)}>Düzenle</button>}
                {canEdit && (m.is_active
                  ? <button className="link warn" onClick={() => setConfirm(m)}>Pasifleştir</button>
                  : <>
                      <button className="link ok" onClick={() => activate(m)}>Etkinleştir</button>
                      <button className="link danger" onClick={() => setPurging(m)}>Kalıcı sil</button>
                    </>)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        Kullanımdan kalkan makine pasifleştirilir: geçmiş verisi korunur, yeni verisi kabul edilmez ve ekranlarda görünmez.
        Yanlışlıkla eklenen makine pasifleştirildikten sonra kalıcı olarak silinebilir (yalnızca 7 günden eski verisi yoksa).
        Değişiklikler birkaç saniye içinde simülatöre ve veri alma servisine yansır.
      </p>

      {editing && lines && (
        <MachineForm machine={editing === 'new' ? null : editing} lines={lines} onClose={() => setEditing(null)}
                     onSaved={() => { reload(); notify.ok(editing === 'new' ? 'Makine eklendi' : `${editing.id} güncellendi`) }} />
      )}
      {confirm && (
        <Confirm
          title={`${confirm.id} pasifleştirilsin mi?`}
          message={`${confirm.name} artık veri göndermeyecek ve ekranlarda görünmeyecek. Geçmiş verisi korunur; daha sonra yeniden etkinleştirebilirsiniz.`}
          confirmLabel="Pasifleştir"
          danger
          onConfirm={() => delJson(`/api/v1/admin/machines/${confirm.id}`).then(reload)}
          done={`${confirm.id} pasifleştirildi`}
          onClose={() => setConfirm(null)}
        />
      )}
      {purging && (
        <Confirm
          title={`${purging.id} kalıcı olarak silinsin mi?`}
          message={`${purging.name}, tüm ölçümleri, alarmları ve OEE kayıtlarıyla birlikte silinecek. Bu işlem geri alınamaz. Yalnızca yanlışlıkla eklenen makineler içindir; 7 günden eski verisi olan makine silinmez. Değişiklik kaydında iz kalır.`}
          confirmLabel="Kalıcı olarak sil"
          danger
          onConfirm={() => delJson(`/api/v1/admin/machines/${purging.id}/purge`).then(reload)}
          done={`${purging.id} kalıcı olarak silindi`}
          onClose={() => setPurging(null)}
        />
      )}
    </>
  )
}
