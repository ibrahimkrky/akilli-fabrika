import { useState } from 'react'
import { delJson, postJson, putJson, useApi } from '../../api.js'
import { Confirm, Field, Modal } from '../../components/ui.jsx'
import { useNotify } from '../../notify.jsx'

function LineForm({ line, onClose, onSaved }) {
  const creating = !line
  const [f, setF] = useState(line || { id: '', name: '', is_production: true })
  const [error, setError] = useState(null)

  async function save(e) {
    e.preventDefault()
    setError(null)
    try {
      if (creating) await postJson('/api/v1/admin/lines', { id: f.id.trim().toLowerCase(), name: f.name, is_production: f.is_production })
      else await putJson(`/api/v1/admin/lines/${line.id}`, { name: f.name })
      onSaved()
      onClose()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <Modal title={creating ? 'Yeni hat' : `${line.id} düzenle`} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="line-form">{creating ? 'Ekle' : 'Kaydet'}</button>
      </>
    }>
      <form id="line-form" className="form-grid" onSubmit={save}>
        <Field label="Hat kodu" hint={creating ? 'Küçük harf, ör. hat3. MQTT konusunda kullanılır.' : 'Kod değiştirilemez'}>
          <input value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} disabled={!creating} required pattern="[a-z][a-z0-9_]{1,19}" />
        </Field>
        <Field label="Hat adı">
          <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required minLength={2} />
        </Field>
        <Field label="Tür" hint={creating ? '' : 'Tür değiştirilemez'}>
          <select value={f.is_production ? 'uretim' : 'yardimci'} disabled={!creating}
                  onChange={(e) => setF({ ...f, is_production: e.target.value === 'uretim' })}>
            <option value="uretim">Üretim hattı (OEE hesaplanır)</option>
            <option value="yardimci">Yardımcı sistemler (yalnızca enerji)</option>
          </select>
        </Field>
        {error && <div className="form-error span2">{error}</div>}
      </form>
    </Modal>
  )
}

export default function Lines({ canEdit }) {
  const { data: lines, reload } = useApi('/api/v1/admin/lines')
  const notify = useNotify()
  const activate = (l) => postJson(`/api/v1/admin/lines/${l.id}/activate`)
    .then(() => { reload(); notify.ok(`${l.name} yeniden etkinleştirildi`) })
    .catch((e) => notify.error(`${l.name} etkinleştirilemedi: ${e.message}`))
  const [editing, setEditing] = useState(null)
  const [confirm, setConfirm] = useState(null)
  const [purging, setPurging] = useState(null)

  return (
    <>
      <div className="toolbar">
        <span className="muted small">{canEdit ? '' : 'Hatları yalnızca sistem yöneticisi değiştirebilir.'}</span>
        {canEdit && <button className="btn primary" onClick={() => setEditing('new')}>+ Yeni hat</button>}
      </div>
      <table className="table">
        <thead><tr><th>Kod</th><th>Ad</th><th>Tür</th><th className="r">Etkin makine</th><th>Durum</th><th /></tr></thead>
        <tbody>
          {(lines || []).map((l) => (
            <tr key={l.id} className={l.is_active ? '' : 'inactive'}>
              <td><b>{l.id}</b></td>
              <td>{l.name}</td>
              <td>{l.is_production ? 'Üretim' : 'Yardımcı'}</td>
              <td className="r">{l.active_machines}</td>
              <td><span className={`pill ${l.is_active ? 'on' : 'off'}`}>{l.is_active ? 'Etkin' : 'Pasif'}</span></td>
              <td className="r actions">
                {canEdit && l.is_active && <button className="link" onClick={() => setEditing(l)}>Düzenle</button>}
                {canEdit && (l.is_active
                  ? <button className="link warn" onClick={() => setConfirm(l)}>Pasifleştir</button>
                  : <>
                      <button className="link ok" onClick={() => activate(l)}>Etkinleştir</button>
                      <button className="link danger" onClick={() => setPurging(l)}>Kalıcı sil</button>
                    </>)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing && <LineForm line={editing === 'new' ? null : editing} onClose={() => setEditing(null)}
                           onSaved={() => { reload(); notify.ok(editing === 'new' ? 'Hat eklendi' : `${editing.name} güncellendi`) }} />}
      {confirm && (
        <Confirm title={`${confirm.name} pasifleştirilsin mi?`}
                 message="Hat yalnızca etkin makinesi yoksa pasifleştirilebilir."
                 confirmLabel="Pasifleştir" danger
                 onConfirm={() => delJson(`/api/v1/admin/lines/${confirm.id}`).then(reload)}
                 done={`${confirm.name} pasifleştirildi`}
                 onClose={() => setConfirm(null)} />
      )}
      {purging && (
        <Confirm title={`${purging.name} kalıcı olarak silinsin mi?`}
                 message="Hat ve OEE kayıtları silinecek. Bu işlem geri alınamaz. Hatta kayıtlı makine (pasifler dahil) varsa önce onları başka hatta taşıyın ya da silin."
                 confirmLabel="Kalıcı olarak sil" danger
                 onConfirm={() => delJson(`/api/v1/admin/lines/${purging.id}/purge`).then(reload)}
                 done={`${purging.name} kalıcı olarak silindi`}
                 onClose={() => setPurging(null)} />
      )}
    </>
  )
}
