import { useState } from 'react'
import { useApi } from '../../api.js'

const ACTIONS = {
  olustur: 'Oluşturdu', guncelle: 'Güncelledi', pasiflestir: 'Pasifleştirdi', etkinlestir: 'Etkinleştirdi',
  parola: 'Parolasını değiştirdi', parola_sifirla: 'Parola sıfırladı',
  fiyat_ekle: 'Fiyat ekledi', fiyat_sil: 'Fiyat sildi', ekle: 'Ekledi', sil: 'Sildi', baslat: 'Başlattı',
}
const ENTITIES = { makine: 'Makine', hat: 'Hat', kullanici: 'Kullanıcı', alarm_kurali: 'Alarm kuralı', tarife: 'Tarife', vardiya: 'Vardiya', senaryo: 'Senaryo' }
const IGNORED = new Set(['updated_at', 'created_at', 'last_login_at', 'active_machines'])

/** Önce/sonra kayıtları arasındaki değişen alanlar */
function changes(before, after) {
  if (!before || !after) return null
  return Object.keys(after)
    .filter((k) => !IGNORED.has(k) && JSON.stringify(before[k]) !== JSON.stringify(after[k]))
    .map((k) => `${k}: ${before[k] ?? '–'} → ${after[k] ?? '–'}`)
}

export default function Audit() {
  const [entity, setEntity] = useState('')
  const { data } = useApi(`/api/v1/admin/audit?limit=200${entity ? `&entity=${entity}` : ''}`, 15000)

  return (
    <>
      <div className="toolbar">
        <select value={entity} onChange={(e) => setEntity(e.target.value)}>
          <option value="">Tüm kayıtlar</option>
          {Object.entries(ENTITIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <table className="table">
        <thead><tr><th>Zaman</th><th>Kullanıcı</th><th>İşlem</th><th>Kayıt</th><th>Değişiklik</th></tr></thead>
        <tbody>
          {(data || []).map((a) => {
            const diff = changes(a.before, a.after)
            return (
              <tr key={a.id}>
                <td>{new Date(a.time).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'medium' })}</td>
                <td>{a.user_email || '–'}</td>
                <td>{ACTIONS[a.action] || a.action}</td>
                <td>{ENTITIES[a.entity] || a.entity} <b>{a.after?.email || a.entity_id}</b></td>
                <td className="small">{diff ? (diff.length ? diff.join(' · ') : 'değişiklik yok') : ''}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </>
  )
}
