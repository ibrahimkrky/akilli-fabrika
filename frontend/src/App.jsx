import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { p95, useLive } from './live.js'
import { onPending, postJson, useApi } from './api.js'
import { useAuth } from './auth.jsx'
import { Field, Modal } from './components/ui.jsx'
import { Icon } from './components/icons.jsx'
import { ThemeToggle } from './theme.jsx'
import { NotifyProvider } from './notify.jsx'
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

/** Kullanıcının beklediği bir istek 250 ms'den uzun sürerse üstte ince bir ilerleme çizgisi gösterir. */
function ProgressBar() {
  const [show, setShow] = useState(false)
  useEffect(() => {
    let t = null
    const off = onPending((n) => {
      clearTimeout(t)
      if (n > 0) t = setTimeout(() => setShow(true), 250)
      else setShow(false)
    })
    return () => { clearTimeout(t); off() }
  }, [])
  return <div className={`progress ${show ? 'on' : ''}`} aria-hidden="true" />
}

const TITLES = [
  ['/makine/', 'Makine'], ['/enerji', 'Enerji ve maliyet'], ['/oee', 'OEE ve üretim'], ['/alarmlar', 'Alarmlar'],
  ['/raporlar', 'Raporlar'], ['/yonetim', 'Yönetim'],
]

/** Sayfa değişince başa kaydırır, sekme başlığını günceller ve odağı içeriğe taşır (ekran okuyucular için). */
function useRouteEffects(mainRef) {
  const { pathname } = useLocation()
  const first = useRef(true)
  useEffect(() => {
    const hit = TITLES.find(([p]) => pathname.startsWith(p))
    const page = pathname.startsWith('/makine/') ? decodeURIComponent(pathname.split('/')[2] || '') : hit?.[1] || 'Genel bakış'
    document.title = `${page} · Akıllı Fabrika`
    window.scrollTo(0, 0)
    if (first.current) first.current = false
    else mainRef.current?.focus({ preventScroll: true })
  }, [pathname, mainRef])
  return pathname
}

function TopBar({ user, onPassword, onLogout, onMenu }) {
  const live = useLive()
  const { counts } = useAlarms()
  const { data: shift } = useApi('/api/v1/shift', 30000)
  const [menu, setMenu] = useState(false)
  const menuRef = useRef(null)
  const lat = p95(live.latencies)
  // Menü dışına tıklanınca ya da Esc'e basılınca kapanır
  useEffect(() => {
    if (!menu) return undefined
    const onDown = (e) => { if (!menuRef.current?.contains(e.target)) setMenu(false) }
    const onKey = (e) => { if (e.key === 'Escape') setMenu(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [menu])
  const initials = (user.full_name || user.email).split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toLocaleUpperCase('tr')
  return (
    <header className="topbar">
      <button className="menu-btn" onClick={onMenu} aria-label="Menüyü aç"><Icon name="menu" size={22} /></button>
      <div className={`topbar-status ${live.connected ? '' : 'offline'}`} title={live.connected ? '' : 'Canlı veri bağlantısı koptu; yeniden bağlanmaya çalışılıyor. Sayfadaki değerler güncel olmayabilir.'}>
        <span className={`dot ${live.connected ? 'on' : 'off'}`} />
        <span>{live.connected ? 'Canlı' : 'Bağlantı yok'}</span>
        <span className="sep" />
        <span title="Yayın zamanından ekrana ulaşana kadar geçen süre, son 300 mesajın %95'lik dilimi (H1 hedefi < 2 sn)">
          Gecikme p95: <b className={lat !== null && lat > 2000 ? 'bad' : ''}>{lat === null ? '–' : `${lat} ms`}</b>
        </span>
        {shift && (
          <>
            <span className="sep" />
            <span className="shift">Vardiya: {shift.label}{shift.active ? '' : ' (bitti)'}</span>
          </>
        )}
      </div>
      <div className="topbar-right">
        <ThemeToggle />
        <Link to="/alarmlar" className={`topbar-bell ${counts.kritik ? 'bad' : counts.open ? 'warn' : ''}`}
              title={counts.open ? `${counts.open} açık alarm` : 'Açık alarm yok'} aria-label="Alarmlar">
          <Icon name="bell" size={20} />
          {counts.open > 0 && <span className="bell-dot" />}
        </Link>
        <div className="usermenu" ref={menuRef}>
          <button className="usermenu-btn" onClick={() => setMenu((v) => !v)} aria-expanded={menu} aria-haspopup="menu">
            <span className="avatar">{initials}</span>
            <span className="usermenu-text">
              <span className="user-name">{user.full_name}</span>
              <span className="user-role">{user.role_name}</span>
            </span>
            <Icon name="chevron" size={16} />
          </button>
          {menu && (
            <div className="usermenu-list" role="menu">
              <button role="menuitem" autoFocus onClick={() => { setMenu(false); onPassword() }}>Parolamı değiştir</button>
              <button role="menuitem" onClick={onLogout}>Çıkış yap</button>
            </div>
          )}
        </div>
      </div>
    </header>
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
  const [navOpen, setNavOpen] = useState(false)
  const mainRef = useRef(null)

  if (user === undefined) return <div className="login"><span className="muted">Yükleniyor…</span></div>
  if (!user) return <Login />
  return <Shell user={user} logout={logout} can={can} pwOpen={pwOpen} setPwOpen={setPwOpen}
                navOpen={navOpen} setNavOpen={setNavOpen} mainRef={mainRef} />
}

function Shell({ user, logout, can, pwOpen, setPwOpen, navOpen, setNavOpen, mainRef }) {
  const pathname = useRouteEffects(mainRef)
  useEffect(() => setNavOpen(false), [pathname, setNavOpen])
  useEffect(() => {
    if (!navOpen) return undefined
    const onKey = (e) => { if (e.key === 'Escape') setNavOpen(false) }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [navOpen, setNavOpen])

  const nav = [
    { to: '/', label: 'Genel bakış', icon: 'home', end: true },
    { to: '/enerji', label: 'Enerji ve maliyet', icon: 'bolt' },
    { to: '/oee', label: 'OEE ve üretim', icon: 'gauge' },
    { to: '/alarmlar', label: 'Alarmlar', icon: 'bell', badge: <AlarmBadge /> },
    can('rapor_al') && { to: '/raporlar', label: 'Raporlar', icon: 'file' },
    (can('makine_yonet') || can('kullanici_yonet') || can('alarm_kurali') || can('tarife_yonet') || can('vardiya_yonet')) && { to: '/yonetim', label: 'Yönetim', icon: 'gear' },
  ].filter(Boolean)

  return (
    <NotifyProvider>
    <AlarmProvider>
    <a className="skip-link" href="#icerik">İçeriğe geç</a>
    <ProgressBar />
    <div className={`layout ${navOpen ? 'nav-open' : ''}`}>
      <div className="nav-scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />
      <aside className="sidebar" aria-label="Ana menü">
        <div className="brand">
          <div className="brand-mark">AF</div>
          <div>
            <div className="brand-title">Akıllı Fabrika</div>
            <div className="brand-sub">Enerji ve üretim izleme</div>
          </div>
        </div>
        <button className="menu-close" onClick={() => setNavOpen(false)} aria-label="Menüyü kapat">×</button>
        <nav>
          {nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? 'active' : '')}>
              <span className="nav-label"><Icon name={n.icon} />{n.label}</span>
              {n.later && <span className="soon">Sırada</span>}
              {n.badge}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main>
        <TopBar user={user} onPassword={() => setPwOpen(true)} onLogout={logout} onMenu={() => setNavOpen(true)} />
        <div className="content" id="icerik" ref={mainRef} tabIndex={-1}>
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
    </NotifyProvider>
  )
}
