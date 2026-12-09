import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from '../auth.jsx'
import { Card } from '../components/ui.jsx'
import Machines from './admin/Machines.jsx'
import Lines from './admin/Lines.jsx'
import Users from './admin/Users.jsx'
import Audit from './admin/Audit.jsx'
import AlarmRules from './admin/AlarmRules.jsx'
import Tariff from './admin/Tariff.jsx'
import ShiftCalendar from './admin/ShiftCalendar.jsx'
import Scenarios from './admin/Scenarios.jsx'

export default function Admin() {
  const { can } = useAuth()
  // Sekmeler role göre görünür; API de aynı kuralları ayrıca uygular
  const tabs = [
    can('makine_yonet') && { to: 'makineler', label: 'Makineler', el: <Machines canEdit /> },
    can('makine_yonet') && { to: 'hatlar', label: 'Hatlar', el: <Lines canEdit={can('hat_yonet')} /> },
    can('tarife_yonet') && { to: 'tarife', label: 'Tarife', el: <Tariff /> },
    (can('vardiya_yonet') || can('makine_yonet')) &&
      { to: 'vardiya', label: 'Vardiya takvimi', el: <ShiftCalendar canEdit={can('vardiya_yonet')} /> },
    can('alarm_kurali') && { to: 'alarm-kurallari', label: 'Alarm kuralları', el: <AlarmRules /> },
    (can('senaryo_baslat') || can('makine_yonet')) &&
      { to: 'senaryolar', label: 'Senaryolar', el: <Scenarios canRun={can('senaryo_baslat')} /> },
    can('kullanici_yonet') && { to: 'kullanicilar', label: 'Kullanıcılar', el: <Users /> },
    can('degisiklik_kaydi') && { to: 'kayit', label: 'Değişiklik kaydı', el: <Audit /> },
  ].filter(Boolean)

  if (!tabs.length) {
    return <div className="page"><h1>Yönetim</h1><p className="muted">Rolünüzün yönetim yetkisi yok.</p></div>
  }

  return (
    <div className="page">
      <div className="page-head"><h1>Yönetim</h1></div>
      <nav className="subnav">
        {/* Mutlak adres: react-router 7'de yıldızlı rota (/yonetim/*) içindeki göreli bağlantı, o anki sekmeye eklenirdi */}
        {tabs.map((t) => <NavLink key={t.to} to={`/yonetim/${t.to}`}>{t.label}</NavLink>)}
      </nav>
      <Card>
        <Routes>
          {tabs.map((t) => <Route key={t.to} path={t.to} element={t.el} />)}
          <Route path="*" element={<Navigate to={`/yonetim/${tabs[0].to}`} replace />} />
        </Routes>
      </Card>
    </div>
  )
}
