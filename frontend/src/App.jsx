import { useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { p95, useLive } from './live.js'
import { postJson, useApi } from './api.js'
import { useAuth } from './auth.jsx'
import { Field, Modal } from './components/ui.jsx'
import Overview from './pages/Overview.jsx'
import MachineDetail from './pages/MachineDetail.jsx'
import Energy from './pages/Energy.jsx'
import Oee from './pages/Oee.jsx'
import Admin from './pages/Admin.jsx'
import Alarms from './pages/Alarms.jsx'
import Reports from './pages/Reports.jsx'
import { AlarmProvider, useAlarms } from './alarms.jsx'
import Login from './pages/Login.jsx'
import Placeholder from './pages/Placeholder.jsx'

function StatusBar() {
  const live = useLive()
  const { data: shift } = useApi('/api/v1/shift', 30000)
  const lat = p95(live.latencies)
  return (
    <div className="statusbar">
      <span className={`dot ${live.connected ? 'on' : 'off'}`} />
      <span>{live.connected ? 'Canlı' : 'Bağlantı yok'}</span>
      <span className="sep" />
      <span title="Yayın zamanından ekrana ulaşana kadar geçen süre, son 300 mesajın %95'lik dilimi (H1 hedefi < 2 sn)">
        Gecikme p95: <b className={lat !== null && lat > 2000 ? 'bad' : ''}>{lat === null ? '–' : `${lat} ms`}</b>
      </span>
      {shift && (
        <>
          <span className="sep" />
          <span>Vardiya: {shift.label}{shift.active ? '' : ' (bitti)'}</span>
        </>
      )}
    </div>
  )
}

function ChangePassword({ onClose }) {
  const [f, setF] = useState({ current_password: '', new_password: '' })
  const [error, setError] = useState(null)
  const [done, setDone] = useState(false)
  async function save(e) {
    e.preventDefault()
    setError(null)
    try {
      await postJson('/api/v1/auth/password', f)
      setDone(true)
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <Modal title="Parolamı değiştir" onClose={onClose} footer={
      done ? <button className="btn primary" onClick={onClose}>Tamam</button> : (
        <>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" form="own-pw">Değiştir</button>
        </>
      )
    }>
      {done ? <p>Parolanız değiştirildi.</p> : (
        <form id="own-pw" onSubmit={save}>
          <Field label="Mevcut parola">
            <input type="password" autoComplete="current-password" value={f.current_password}
                   onChange={(e) => setF({ ...f, current_password: e.target.value })} required />
          </Field>
          <Field label="Yeni parola" hint="En az 10 karakter; harf ve rakam/sembol içermeli">
            <input type="password" autoComplete="new-password" value={f.new_password} minLength={10}
                   onChange={(e) => setF({ ...f, new_password: e.target.value })} required />
          </Field>
          {error && <div className="form-error">{error}</div>}
        </form>
      )}
    </Modal>
  )
}

function AlarmBadge() {
  const { counts } = useAlarms()
  if (!counts.open) return null
  return (
    <span className={`count ${counts.kritik ? 'bad' : 'warn'}`} title={`${counts.unacked} onaylanmamış`}>
      {counts.open}
    </span>
  )
}

export default function App() {
  const { user, logout, can } = useAuth()
  const [pwOpen, setPwOpen] = useState(false)

  if (user === undefined) return <div className="login"><span className="muted">Yükleniyor…</span></div>
  if (!user) return <Login />

  const nav = [
    { to: '/', label: 'Genel bakış', end: true },
    { to: '/enerji', label: 'Enerji ve maliyet' },
    { to: '/oee', label: 'OEE ve üretim' },
    { to: '/alarmlar', label: 'Alarmlar', badge: <AlarmBadge /> },
    can('rapor_al') && { to: '/raporlar', label: 'Raporlar' },
    (can('makine_yonet') || can('kullanici_yonet') || can('alarm_kurali') || can('tarife_yonet') || can('vardiya_yonet')) && { to: '/yonetim', label: 'Yönetim' },
  ].filter(Boolean)

  return (
    <AlarmProvider>
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">AF</div>
          <div>
            <div className="brand-title">Akıllı Fabrika</div>
            <div className="brand-sub">Enerji ve üretim izleme</div>
          </div>
        </div>
        <nav>
          {nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? 'active' : '')}>
              {n.label}
              {n.later && <span className="soon">Sırada</span>}
              {n.badge}
            </NavLink>
          ))}
        </nav>
        <div className="userbox">
          <div className="user-name">{user.full_name}</div>
          <div className="user-role">{user.role_name}</div>
          <div className="user-actions">
            <button className="link light" onClick={() => setPwOpen(true)}>Parola</button>
            <button className="link light" onClick={logout}>Çıkış yap</button>
          </div>
        </div>
      </aside>
      <main>
        <StatusBar />
        <div className="content">
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/makine/:id" element={<MachineDetail />} />
            <Route path="/enerji" element={<Energy />} />
            <Route path="/oee" element={<Oee />} />
            <Route path="/yonetim/*" element={<Admin />} />
            <Route path="/alarmlar" element={<Alarms />} />
            <Route path="/raporlar" element={can('rapor_al') ? <Reports /> : <Placeholder title="Bu sayfayı görüntüleme yetkiniz yok" items={[]} />} />
            <Route path="*" element={<Placeholder title="Sayfa bulunamadı" items={[]} />} />
          </Routes>
        </div>
      </main>
      {pwOpen && <ChangePassword onClose={() => setPwOpen(false)} />}
    </div>
    </AlarmProvider>
  )
}
