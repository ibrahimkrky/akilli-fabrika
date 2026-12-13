import { useMemo } from 'react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../api.js'
import { useLive } from '../live.js'
import { clock, num, pct, tl } from '../format.js'
import { areaGradient, Card, Gauge, Kpi, KpiGroup, MachineCard, PctPill, ShareBar, mergeLive, oeeColor, paletteAt, rank } from '../components/ui.jsx'
import { Link } from 'react-router-dom'
import { useAlarms } from '../alarms.jsx'
import { Icon } from '../components/icons.jsx'

export default function Overview() {
  const live = useLive()
  const { counts } = useAlarms()
  const { data: summary } = useApi('/api/v1/kpi/summary', 5000)
  const { data: machines, error } = useApi('/api/v1/machines', 10000)
  const { data: history } = useApi('/api/v1/power/plant?minutes=10')
  const { data: ambient } = useApi('/api/v1/ambient/latest', 30000)
  const { data: anomaly } = useApi('/api/v1/anomaly', 30000)
  const anomalyBy = Object.fromEntries((anomaly?.machines || []).map((x) => [x.machine_id, x]))

  // Geçmiş (5 sn) + canlı (1 sn) tesis gücü
  const series = useMemo(() => {
    const firstLive = live.plant[0]?.t ?? Infinity
    const past = (history || [])
      .map((r) => ({ t: Date.parse(r.time), kw: r.power_kw }))
      .filter((r) => r.t < firstLive)
    return [...past, ...live.plant].slice(-600)
  }, [history, live.plant])

  const liveTotal = live.plant.at(-1)?.kw ?? summary?.total_power_kw
  const plant = summary?.plant
  const byLine = useMemo(() => {
    const groups = {}
    ;(machines || []).forEach((m) => {
      ;(groups[m.line_id] ||= { id: m.line_id, name: m.line_name, items: [] }).items.push(mergeLive(m, live))
    })
    return Object.values(groups)
  }, [machines, live])
  const lineKpi = Object.fromEntries((summary?.lines || []).map((l) => [l.ref, l]))

  return (
    <div className="page">
      <div className="page-head">
        <h1>Genel bakış</h1>
        {error && <span className="error">API'ye ulaşılamıyor: {error}</span>}
      </div>

      <div className="grid-main">
        <KpiGroup title="Bugünün özeti" sub="Tesis geneli, canlı">
          <Kpi icon="bolt" color="var(--warn)" label="Anlık toplam güç" value={num(liveTotal, 1)} unit="kW"
               sub={`${summary?.reporting_assets ?? '–'} / ${summary?.active_assets ?? '–'} varlık veri gönderiyor`} />
          <Kpi icon="battery" color="var(--accent)" label="Bugünkü enerji" value={num(summary?.today_energy_kwh, 1)} unit="kWh"
               sub={`Yardımcı sistemler ${num(summary?.today_aux_energy_kwh, 1)} kWh`} />
          <Kpi icon="box" color="var(--pink)" label="Birim ürün başına enerji" value={num(plant?.kwh_per_unit, 2)} unit="kWh/adet"
               sub={`${num(plant?.output_parts, 0)} adet hat çıktısı`} />
          <Link to="/enerji" className="kpi-link">
            <Kpi icon="coin" color="var(--maint)" label="Bugünkü enerji maliyeti" value={tl(summary?.today_cost)}
                 sub={summary?.today_cost == null ? 'Birim fiyat tanımlanmamış'
                   : `Vardiya ${tl(summary.shift_cost)} · ${tl(summary.cost_per_unit)}/adet`}
                 tone={summary?.today_cost == null ? 'muted' : ''} />
          </Link>
          <Link to="/alarmlar" className="kpi-link">
            <Kpi icon="bell" color={counts.kritik ? 'var(--bad)' : counts.unacked ? 'var(--warn)' : 'var(--ok)'}
                 label="Açık alarm" value={counts.open}
                 sub={counts.open ? `${counts.unacked} onaylanmamış · ${counts.kritik} kritik` : 'Tüm makineler sınırlar içinde'}
                 tone={counts.kritik ? 'alert' : counts.unacked ? 'warn' : ''} />
          </Link>
        </KpiGroup>

        <Card title="Tesis OEE" sub="Güncel vardiya" className="gauge-card">
          <div className="big-value" style={{ color: oeeColor(plant?.oee) }}>{pct(plant?.oee)}</div>
          <div className="muted small">
            {plant ? `Kullanılabilirlik ${pct(plant.availability, 0)} · Performans ${pct(plant.performance, 0)} · Kalite ${pct(plant.quality, 0)}` : '–'}
          </div>
          <Gauge value={plant?.oee} color={oeeColor(plant?.oee)} />
        </Card>
      </div>

      <div className="grid-main">
        <Card title="Tesis toplam gücü" sub="Son 10 dakika, canlı">
          <div className="chart">
            <ResponsiveContainer width="100%" height={240}>
              <AreaChart data={series} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                {areaGradient('gPlant')}
                <CartesianGrid stroke="var(--grid)" vertical={false} />
                <XAxis dataKey="t" type="number" domain={['dataMin', 'dataMax']} tickFormatter={clock}
                       tick={{ fontSize: 11 }} minTickGap={60} axisLine={false} tickLine={false} />
                <YAxis tickFormatter={(v) => `${num(v, 0)} kW`} tick={{ fontSize: 11 }} width={64} domain={[0, 'auto']} axisLine={false} tickLine={false} />
                <Tooltip labelFormatter={clock} formatter={(v) => [`${num(v, 1)} kW`, 'Güç']} />
                <Area type="monotone" dataKey="kw" stroke="var(--accent)" fill="url(#gPlant)"
                      strokeWidth={2} isAnimationActive={false} dot={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card title="Hatlar" sub="Vardiya OEE'si">
          <table className="table">
            <thead><tr><th>#</th><th>Hat</th><th>OEE</th><th className="r">kWh</th></tr></thead>
            <tbody>
              {(summary?.lines || []).map((l, i) => (
                <tr key={l.ref}>
                  <td className="rank">{rank(i)}</td>
                  <td>{byLine.find((x) => x.id === l.ref)?.name || l.ref}<ShareBar value={l.oee} color={paletteAt(i)} /></td>
                  <td><PctPill value={l.oee} color={paletteAt(i)} /></td>
                  <td className="r">{num(l.energy_kwh, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>

      {byLine.map((line) => {
        const k = lineKpi[line.id]
        return (
          <Card key={line.id} title={line.name}
                sub={k ? `${num(k.energy_kwh, 1)} kWh · ${num(k.kwh_per_unit, 2)} kWh/adet` : `${line.items.length} varlık`}
                right={k && <PctPill value={k.oee} color={oeeColor(k.oee)} digits={1} />}>
            <div className="machines">
              {line.items.map((m) => <MachineCard key={m.id} m={m} anomaly={anomalyBy[m.id]} />)}
            </div>
          </Card>
        )
      })}

      <Card title="Ortam ölçümleri" sub="Sıcaklık, nem ve CO₂">
        <div className="ambient">
          {(ambient || []).map((s) => {
            const l = live.ambient[s.id]
            return (
              <div key={s.id} className="ambient-item">
                <div className="kpi-icon" style={{ '--c': 'var(--maint)' }}><Icon name="thermo" size={20} /></div>
                <div className="muted">{s.name}</div>
                <div><b>{num(l?.sicaklik_c ?? s.temperature_c, 1)}</b> °C</div>
                <div>Nem %{num(l?.nem_yuzde ?? s.humidity_pct, 0)}</div>
                <div>CO₂ {num(l?.co2_ppm ?? s.co2_ppm, 0)} ppm</div>
              </div>
            )
          })}
        </div>
      </Card>
    </div>
  )
}
