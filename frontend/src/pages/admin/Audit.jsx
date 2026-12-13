import { useMemo, useState } from 'react'
import { useApi } from '../../api.js'
import { ACTIONS, ENTITIES, auditLines, auditSubject } from '../../audit.js'

// Rol adları sabittir (sunucudaki ROLES ile aynı); rol listesini okuma yetkisi olmayanlar için de çalışır
const ROLES = {
  operator: 'Operatör', isletme_yoneticisi: 'İşletme yöneticisi', makine_muhendisi: 'Makine mühendisi',
  sistem_yoneticisi: 'Sistem yöneticisi',
}

const byId = (rows, value) => Object.fromEntries((rows || []).map((r) => [String(r.id), value(r)]))

export default function Audit() {
  const [entity, setEntity] = useState('')
  const { data } = useApi(`/api/v1/admin/audit?limit=200${entity ? `&entity=${entity}` : ''}`, 15000)
  // Ad listeleri yetki gerektirir; okunamazsa kodlar gösterilir
  const { data: lines } = useApi('/api/v1/admin/lines')
  const { data: users } = useApi('/api/v1/admin/users')
  const dicts = useMemo(() => ({
    roles: ROLES,
    lines: byId(lines, (l) => l.name),
    users: byId(users, (u) => u),
  }), [lines, users])

  return (
    <>
      <div className="toolbar">
        <select value={entity} onChange={(e) => setEntity(e.target.value)} aria-label="Kayıt türü">
          <option value="">Tüm kayıtlar</option>
          {Object.entries(ENTITIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </div>
      <table className="table audit">
        <thead><tr><th>Zaman</th><th>Kullanıcı</th><th>İşlem</th><th>Kayıt</th><th>Değişiklik</th></tr></thead>
        <tbody>
          {(data || []).map((a) => {
            const subject = auditSubject(a, dicts)
            const lines = auditLines(a, dicts)
            const actor = Object.values(dicts.users).find((u) => u.email === a.user_email)
            return (
              <tr key={a.id}>
                <td className="nowrap">{new Date(a.time).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' })}</td>
                <td>
                  {actor?.full_name || a.user_email || 'Sistem'}
                  {actor && <div className="muted small">{a.user_email}</div>}
                </td>
                <td>{ACTIONS[a.action] || a.action}</td>
                <td>
                  <span className="muted small">{ENTITIES[a.entity] || a.entity}</span>
                  <div><b>{subject.main}</b>{subject.sub && <span className="muted"> · {subject.sub}</span>}</div>
                </td>
                <td className="small">
                  {lines.length === 0 && <span className="muted">{a.before && a.after ? 'Değişen alan yok' : '–'}</span>}
                  {lines.map((l, i) => (
                    <div key={i} className="change">
                      <span className="muted">{l.label}:</span>{' '}
                      {l.from !== undefined
                        ? <><span className="muted">{l.from}</span> <span aria-label="yeni değer">→</span> <b>{l.to}</b></>
                        : <b>{l.to}</b>}
                    </div>
                  ))}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {data && !data.length && <p className="empty">Kayıt yok.</p>}
    </>
  )
}
