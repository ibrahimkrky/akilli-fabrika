import { useState } from 'react'
import { postJson, putJson, useApi } from '../../api.js'
import { useAuth } from '../../auth.jsx'
import { Field, Modal } from '../../components/ui.jsx'
import { useNotify } from '../../notify.jsx'

const PW_HINT = 'En az 10 karakter; harf ve rakam/sembol içermeli'

function UserForm({ user, roles, onClose, onSaved }) {
  const creating = !user
  const [f, setF] = useState(user || { email: '', full_name: '', role_id: 'operator', is_active: true, password: '' })
  const [error, setError] = useState(null)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function save(e) {
    e.preventDefault()
    setError(null)
    try {
      const body = { full_name: f.full_name, role_id: f.role_id, is_active: f.is_active }
      if (creating) await postJson('/api/v1/admin/users', { ...body, email: f.email, password: f.password })
      else await putJson(`/api/v1/admin/users/${user.id}`, body)
      onSaved()
      onClose()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <Modal title={creating ? 'Yeni kullanıcı' : user.email} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="user-form">{creating ? 'Ekle' : 'Kaydet'}</button>
      </>
    }>
      <form id="user-form" className="form-grid" onSubmit={save}>
        <Field label="E-posta">
          <input type="email" value={f.email} onChange={set('email')} disabled={!creating} required />
        </Field>
        <Field label="Ad soyad">
          <input value={f.full_name} onChange={set('full_name')} required minLength={2} />
        </Field>
        <Field label="Rol">
          <select value={f.role_id} onChange={set('role_id')}>
            {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </Field>
        {creating && (
          <Field label="Geçici parola" hint={PW_HINT}>
            <input type="password" autoComplete="new-password" value={f.password} onChange={set('password')} required minLength={10} />
          </Field>
        )}
        <label className="check span2">
          <input type="checkbox" checked={f.is_active} onChange={set('is_active')} /> Hesap etkin (pasif kullanıcı giriş yapamaz)
        </label>
        {error && <div className="form-error span2">{error}</div>}
      </form>
    </Modal>
  )
}

function ResetPassword({ user, onClose }) {
  const [pw, setPw] = useState('')
  const [error, setError] = useState(null)
  async function save(e) {
    e.preventDefault()
    try {
      await postJson(`/api/v1/admin/users/${user.id}/password`, { new_password: pw })
      onClose()
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <Modal title={`Parola sıfırla: ${user.email}`} onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="pw-form">Sıfırla</button>
      </>
    }>
      <form id="pw-form" onSubmit={save}>
        <Field label="Yeni parola" hint={PW_HINT}>
          <input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} required minLength={10} />
        </Field>
        {error && <div className="form-error">{error}</div>}
      </form>
    </Modal>
  )
}

export default function Users() {
  const { user: me } = useAuth()
  const { data: users, reload } = useApi('/api/v1/admin/users')
  const notify = useNotify()
  const { data: roles } = useApi('/api/v1/admin/roles')
  const [editing, setEditing] = useState(null)
  const [resetting, setResetting] = useState(null)
  const roleName = Object.fromEntries((roles || []).map((r) => [r.id, r.name]))
  const fmt = (t) => (t ? new Date(t).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' }) : '–')

  return (
    <>
      <div className="toolbar">
        <span />
        <button className="btn primary" onClick={() => setEditing('new')} disabled={!roles}>+ Yeni kullanıcı</button>
      </div>
      <table className="table">
        <thead><tr><th>Ad soyad</th><th>E-posta</th><th>Rol</th><th>Son giriş</th><th>Durum</th><th /></tr></thead>
        <tbody>
          {(users || []).map((u) => (
            <tr key={u.id} className={u.is_active ? '' : 'inactive'}>
              <td><b>{u.full_name}</b>{u.id === me.id && <span className="muted"> (siz)</span>}</td>
              <td>{u.email}</td>
              <td>{roleName[u.role_id] || u.role_id}</td>
              <td>{fmt(u.last_login_at)}</td>
              <td><span className={`pill ${u.is_active ? 'on' : 'off'}`}>{u.is_active ? 'Etkin' : 'Pasif'}</span></td>
              <td className="r actions">
                <button className="link" onClick={() => setEditing(u)}>Düzenle</button>
                <button className="link" onClick={() => setResetting(u)}>Parola sıfırla</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {editing && roles && <UserForm user={editing === 'new' ? null : editing} roles={roles} onClose={() => setEditing(null)}
                                     onSaved={() => { reload(); notify.ok(editing === 'new' ? 'Kullanıcı eklendi' : `${editing.full_name} güncellendi`) }} />}
      {resetting && <ResetPassword user={resetting} onClose={() => setResetting(null)} />}
    </>
  )
}
