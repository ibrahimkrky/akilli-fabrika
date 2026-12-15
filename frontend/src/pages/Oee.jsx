import { Link } from 'react-router-dom'
import { useApi } from '../api.js'
import { num, pct } from '../format.js'
import { Card, Gauge, Kpi, KpiGroup, PctPill, oeeColor } from '../components/ui.jsx'

function Row({ k, name, to }) {
  const dur = (s) => (s == null ? '–' : `${num(s / 60, 0)} dk`)
  return (
    <tr>
      <td className="full">{to ? <Link to={to}><b>{k.ref}</b></Link> : <b>{name || k.ref}</b>} {to && name}</td>
      <td className="r" data-label="Planlı">{dur(k.planned_s)}</td>
      <td className="r" data-label="Duruş">{dur(k.down_s)}</td>
      <td className="r" data-label="A">{pct(k.availability)}</td>
      <td className="r" data-label="P">{pct(k.performance)}</td>
      <td className="r" data-label="Q">{pct(k.quality)}</td>
      <td className="r" data-label="OEE"><PctPill value={k.oee} color={oeeColor(k.oee)} digits={1} /></td>
      <td className="r" data-label="İyi">{num(k.good_parts, 0)}</td>
      <td className="r" data-label="Fire">{num(k.scrap_parts, 0)}</td>
      <td className="r" data-label="kWh">{num(k.energy_kwh, 1)}</td>
      <td className="r" data-label="kWh/adet">{num(k.kwh_per_unit, 3)}</td>
    </tr>
  )
}

const HEAD = (
  <thead>
    <tr>
      <th>Kapsam</th><th className="r">Planlı</th><th className="r">Duruş</th><th className="r">A</th>
      <th className="r">P</th><th className="r">Q</th><th className="r">OEE</th><th className="r">İyi</th>
      <th className="r">Fire</th><th className="r">kWh</th><th className="r">kWh/adet</th>
    </tr>
  </thead>
)

export default function Oee() {
  const { data: kpis } = useApi('/api/v1/kpi/oee', 5000)
  const { data: machines } = useApi('/api/v1/machines')
  const { data: shift } = useApi('/api/v1/shift', 30000)
  const names = Object.fromEntries((machines || []).map((m) => [m.id, m.name]))
  const lineNames = Object.fromEntries((machines || []).map((m) => [m.line_id, m.line_name]))
  const by = (scope) => (kpis || []).filter((k) => k.scope === scope)
  const plant = by('tesis')[0]
  const aux = by('yardimci')[0]

  return (
    <div className="page">
      <div className="page-head">
        <h1>OEE ve üretim</h1>
        <span className="muted">{shift ? `Vardiya ${shift.label}` : ''}</span>
      </div>
      <div className="grid-side">
        <Card title="Tesis OEE" sub="A × P × Q" className="gauge-card">
          <div className="big-value" style={{ color: oeeColor(plant?.oee) }}>{pct(plant?.oee)}</div>
          <div className="muted small">{num(plant?.good_parts, 0)} iyi · {num(plant?.scrap_parts, 0)} fire adet</div>
          <Gauge value={plant?.oee} color={oeeColor(plant?.oee)} />
        </Card>
        <KpiGroup title="Bileşenler" sub="Güncel vardiya, tesis geneli">
          <Kpi icon="activity" color="var(--accent)" label="Kullanılabilirlik (A)" value={pct(plant?.availability)}
               sub={plant ? `Duruş ${num((plant.down_s ?? 0) / 60, 0)} dk` : ''} />
          <Kpi icon="cycle" color="var(--warn)" label="Performans (P)" value={pct(plant?.performance)} sub="İdeal çevrime göre" />
          <Kpi icon="check" color="var(--maint)" label="Kalite (Q)" value={pct(plant?.quality)} sub="İyi / toplam adet" />
          <Kpi icon="battery" color="var(--pink)" label="Yardımcı sistem enerjisi" value={num(aux?.energy_kwh, 1)} unit="kWh"
               sub="Makinelere dağıtılmaz" />
        </KpiGroup>
      </div>

      <Card title="Hat ve tesis" sub="Toplam süre ve adetlerden">
        <table className="table cards thirds">
          {HEAD}
          <tbody>
            {by('hat').map((k) => <Row key={k.ref} k={k} name={lineNames[k.ref]} />)}
            {plant && <Row k={plant} name="Tesis" />}
          </tbody>
        </table>
        <p className="muted small">
          Hat ve tesis OEE'si makine ortalaması değil, toplam süre ve adetlerden hesaplanır. Hat birim enerjisinin paydası,
          hattın son makinesinin iyi ürün adedidir (seri hatta parça her makinede yeniden sayılmaz).
        </p>
      </Card>

      <Card title="Makineler" sub="Vardiyada üretim yapan makineler">
        <table className="table cards thirds">
          {HEAD}
          <tbody>
            {by('makine').filter((k) => k.oee !== null).map((k) => (
              <Row key={k.ref} k={k} name={names[k.ref]} to={`/makine/${k.ref}`} />
            ))}
          </tbody>
        </table>
        <p className="muted small">
          Duruş = arıza + beklemede. Planlı bakım ve vardiya dışı (kapalı) süre planlı süreden düşülür.
          Performans 1 ile sınırlandırılır.
        </p>
      </Card>
    </div>
  )
}
