import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../api.js'
import { useLive } from '../live.js'
import { STATUS, clock, dateTime, duration, hm, num, pct } from '../format.js'
import { SeverityPill, useAlarms } from '../alarms.jsx'
import { Bar, Card, Kpi, StatusBadge, mergeLive } from '../components/ui.jsx'

const RANGES = [
  { key: '15m', label: '15 dk', ms: 15 * 60e3 },
  { key: '1h', label: '1 saat', ms: 3600e3 },
  { key: '8h', label: '8 saat', ms: 8 * 3600e3 },
  { key: '24h', label: '24 saat', ms: 24 * 3600e3 },
]

function StatusTimeline({ points, from, to }) {
  if (!points?.length) return <div className="muted">Üretim verisi yok</div>
  const span = to - from
  const segs = points.map((p, i) => {
    const start = Math.max(Date.parse(p.time), from)
    const end = i + 1 < points.length ? Date.parse(points[i + 1].time) : to
    return { status: p.status, left: ((start - from) / span) * 100, width: ((Math.min(end, start + 15e3) - start) / span) * 100 }
  })
  return (
    <div>
      <div className="timeline">
        {segs.map((s, i) => (
          <div key={i} style={{ left: `${s.left}%`, width: `${s.width}%`, background: (STATUS[s.status] || STATUS.kapali).color }} />
        ))}
      </div>
      <div className="timeline-axis"><span>{hm(from)}</span><span>{hm(to)}</span></div>
      <div className="legend">
        {Object.entries(STATUS).map(([k, v]) => (
          <span key={k}><i style={{ background: v.color }} />{v.label}</span>
        ))}
      </div>
    </div>
  )
}

const STATE_LABEL = { calisiyor: 'çalışırken', beklemede: 'beklemedeyken' }

function AnomalyCard({ data }) {
  const pts = (data?.points || []).map((p) => ({ ...p, t: Date.parse(p.time) }))
  const last = pts[pts.length - 1]
  const th = data?.threshold ?? 3.5
  const flaggedCount = pts.filter((p) => p.flagged).length
  const top = Math.max(th + 1, ...pts.map((p) => Math.abs(p.score ?? 0)))
  return (
    <Card title="Anomali skoru" right={
      last?.score != null
        ? <span className={last.flagged ? 'anomaly-pill on' : 'anomaly-pill'}>{last.flagged ? 'Olağan dışı' : 'Olağan'} · skor {num(last.score, 1)}</span>
        : <span className="muted">{last?.reason || 'henüz hesaplanmadı'}</span>
    }>
      <p className="muted small">
        Son dakikanın ortalama gücü, makinenin aynı durumdaki (çalışıyor / beklemede) son 2 saatiyle karşılaştırılır.
        ±1: son 2 saatteki dakikaların %80'inin kaldığı aralığın sınırı. Skor ±{num(th, 1)} dışına çıkınca olağan dışı işaretlenir.
        Alarm üretmez; kural tabanlı alarmları tamamlayan deneysel bir göstergedir (FR-13).
        {last?.median_kw != null && <> Son değer: {num(last.power_kw, 1)} kW; {STATE_LABEL[last.state] || ''} olağan düzey {num(last.median_kw, 1)} kW.</>}
      </p>
      {pts.length > 0 ? (
        <div className="chart">
          <ResponsiveContainer width="100%" height={160}>
            <LineChart data={pts} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="t" type="number" domain={['dataMin', 'dataMax']} tickFormatter={hm} tick={{ fontSize: 11 }} minTickGap={60} />
              <YAxis tick={{ fontSize: 11 }} width={60} domain={[-top, top]} tickFormatter={(v) => num(v, 0)} />
              <ReferenceArea y1={th} y2={top} fill="var(--bad)" fillOpacity={0.08} />
              <ReferenceArea y1={-top} y2={-th} fill="var(--bad)" fillOpacity={0.08} />
              <ReferenceLine y={0} stroke="var(--muted)" />
              <Tooltip labelFormatter={clock} formatter={(v) => [v == null ? '-' : num(v, 2), 'Skor']} />
              <Line type="stepAfter" dataKey="score" stroke="var(--accent)" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      ) : <p className="empty">Bu aralıkta skor yok.</p>}
      {pts.length > 0 && <div className="muted small">Bu aralıkta {flaggedCount} olağan dışı dakika · dakikalık</div>}
    </Card>
  )
}

export default function MachineDetail() {
  const { id } = useParams()
  const live = useLive()
  const [range, setRange] = useState(RANGES[0])
  // Sorgu adresleri dakikada bir ilerleyen `tick`'e bağlı: aralık değişince ve dakikada bir yenilenir
  const [tick, setTick] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setTick(Date.now()), 60000)
    return () => clearInterval(t)
  }, [])
  const from = new Date(tick - range.ms).toISOString()
  const hourAgo = new Date(tick - 3600e3).toISOString()
  const { data: machine, error } = useApi(`/api/v1/machines/${id}`, 5000)
  const { rules, version } = useAlarms()
  const ar01 = rules['AR-01']
  const { data: alarms } = useApi(`/api/v1/alarms?durum=tumu&machine_id=${id}&limit=15&v=${version}`)
  const { data: tel } = useApi(`/api/v1/machines/${id}/telemetry?from=${from}`)
  const { data: anomaly } = useApi(`/api/v1/machines/${id}/anomaly?from=${new Date(tick - Math.max(range.ms, 3600e3)).toISOString()}`)
  const { data: prod } = useApi(machine?.is_production ? `/api/v1/machines/${id}/production?from=${hourAgo}` : null)

  const m = machine ? mergeLive(machine, live) : null
  const liveSeries = live.series[id] || []

  const series = useMemo(() => {
    if (range.key === '15m') {
      const past = (tel?.points || []).map((p) => ({ t: Date.parse(p.time), kw: p.power_kw }))
      const firstLive = liveSeries[0]?.t ?? Infinity
      return [...past.filter((p) => p.t < firstLive), ...liveSeries]
    }
    return (tel?.points || []).map((p) => ({ t: Date.parse(p.time), kw: p.power_kw, max: p.max_power_kw }))
  }, [tel, liveSeries, range])

  if (error) return <div className="page"><p className="error">{error}</p><Link to="/">← Genel bakış</Link></div>
  if (!m) return <div className="page muted">Yükleniyor…</div>

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <Link to="/" className="muted">← Genel bakış</Link>
          <h1>{m.id} · {m.name}</h1>
          <div className="muted">{m.line_name}</div>
        </div>
        {m.is_production && <StatusBadge status={m.status} />}
      </div>

      <div className="kpis">
        <Kpi label="Anlık güç" value={num(m.active_power, 1)} unit="kW" sub={`Nominal ${num(m.nominal_kw, 1)} kW`} />
        <Kpi label="Güç faktörü" value={num(m.power_factor, 2)} sub="cos φ" />
        <Kpi label="Vardiya enerjisi" value={num(m.shift_energy_kwh, 1)} unit="kWh" />
        {m.is_production && <Kpi label="Birim enerji" value={num(m.kwh_per_unit, 3)} unit="kWh/adet" />}
        {m.is_production && <Kpi label="Son çevrim" value={num(m.cycle_time, 1)} unit="sn" sub={`İdeal ${num(m.ideal_cycle_s, 0)} sn`} />}
      </div>

      <Card title="Güç tüketimi" right={
        <div className="tabs">
          {RANGES.map((r) => (
            <button key={r.key} className={r.key === range.key ? 'active' : ''} onClick={() => setRange(r)}>{r.label}</button>
          ))}
        </div>
      }>
        <div className="chart">
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={series} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="t" type="number" domain={['dataMin', 'dataMax']} tickFormatter={range.ms > 3600e3 ? hm : clock}
                     tick={{ fontSize: 11 }} minTickGap={60} />
              <YAxis unit=" kW" tick={{ fontSize: 11 }} width={60} domain={[0, (max) => Math.max(max, m.nominal_kw * 1.25)]} />
              <Tooltip labelFormatter={clock} formatter={(v, n) => [`${num(v, 2)} kW`, n === 'max' ? 'En yüksek' : 'Güç']} />
              <ReferenceLine y={m.nominal_kw} stroke="var(--muted)" strokeDasharray="4 4" label={{ value: 'Nominal', fontSize: 11, fill: 'var(--muted)', position: 'insideTopRight' }} />
              {(!ar01 || ar01.enabled) && <ReferenceLine y={m.nominal_kw * (ar01?.open_threshold ?? 1.15)} stroke="var(--bad)" strokeDasharray="4 4" label={{ value: `%${Math.round((ar01?.open_threshold ?? 1.15) * 100)} (AR-01)`, fontSize: 11, fill: 'var(--bad)', position: 'insideTopRight' }} />}
              <Line type="monotone" dataKey="kw" stroke="var(--accent)" strokeWidth={2} dot={false} isAnimationActive={false} />
              {range.key !== '15m' && <Line type="monotone" dataKey="max" stroke="var(--accent)" strokeOpacity={0.35} dot={false} isAnimationActive={false} />}
            </LineChart>
          </ResponsiveContainer>
        </div>
        <div className="muted small">Çözünürlük: {range.key === '15m' ? 'ham (1 sn) + canlı' : tel?.resolution}</div>
      </Card>

      <AnomalyCard data={anomaly} />

      {m.is_production && (
        <div className="grid2">
          <Card title="OEE (güncel vardiya)" right={<b className="big">{pct(m.oee)}</b>}>
            <Bar label="Kullanılabilirlik (A)" value={m.availability} />
            <Bar label="Performans (P)" value={m.performance} />
            <Bar label="Kalite (Q)" value={m.quality} />
            <div className="muted small">İyi {num(m.good_parts, 0)} · Fire {num(m.scrap_parts, 0)} adet</div>
          </Card>
          <Card title="Durum geçmişi" right={<span className="muted">son 1 saat</span>}>
            <StatusTimeline points={prod?.points} from={tick - 3600e3} to={tick} />
          </Card>
        </div>
      )}

      <Card title="Alarmlar" right={<span className="muted">son 7 gün</span>}>
        {alarms && !alarms.length && <p className="empty">Bu makinede son 7 günde alarm yok.</p>}
        {alarms?.length > 0 && (
          <table className="table">
            <thead><tr><th>Önem</th><th>Kural</th><th>Açıldı</th><th className="r">Süre</th><th>Ayrıntı</th><th>Durum</th></tr></thead>
            <tbody>
              {alarms.map((a) => (
                <tr key={a.id}>
                  <td><SeverityPill severity={a.severity} /></td>
                  <td><b>{a.rule_id}</b> {a.rule_name}</td>
                  <td>{dateTime(a.opened_at)}</td>
                  <td className="r">{duration(a.duration_s)}</td>
                  <td>{a.message}{a.close_reason && <div className="small muted">Kapanış: {a.close_reason}</div>}</td>
                  <td>{a.closed_at ? 'Kapandı' : <Link to="/alarmlar" className="link"><b>{a.acked_at ? 'Onaylandı' : 'Açık'}</b></Link>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
