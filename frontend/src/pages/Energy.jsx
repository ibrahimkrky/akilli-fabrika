import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../api.js'
import { useAuth } from '../auth.jsx'
import { LINE_COLORS, PERIOD_COLORS, hm, num, tl } from '../format.js'
import { Card, Kpi } from '../components/ui.jsx'

/** Zaman aralıkları yerel saate göre (fabrika saat dilimi ile tarayıcı aynı varsayılır) */
function rangeOf(key) {
  const now = new Date()
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  switch (key) {
    case 'dun': return { from: new Date(midnight - 864e5), to: midnight, bucket: 'saat' }
    case '7g': return { from: new Date(midnight - 6 * 864e5), to: now, bucket: 'gun' }
    case 'ay': return { from: new Date(now.getFullYear(), now.getMonth(), 1), to: now, bucket: 'gun' }
    default: return { from: midnight, to: now, bucket: 'saat' }
  }
}
const RANGES = [
  { key: 'bugun', label: 'Bugün' }, { key: 'dun', label: 'Dün' }, { key: '7g', label: 'Son 7 gün' }, { key: 'ay', label: 'Bu ay' },
]
const GROUPS = [{ key: 'hat', label: 'Hat' }, { key: 'makine', label: 'Makine' }, { key: 'dilim', label: 'Tarife dilimi' }]
const METRICS = [{ key: 'energy_kwh', label: 'kWh' }, { key: 'cost', label: 'TL' }]
const MACHINE_COLORS = ['#2f6fb0', '#5b8fd1', '#8fb4e3', '#1e4f80', '#d9822b', '#eda35c', '#f3c38f', '#a85f15', '#7a8796', '#aab4bf']

function Tabs({ items, value, onChange }) {
  return (
    <div className="tabs">
      {items.map((i) => (
        <button key={i.key} className={i.key === value ? 'active' : ''} onClick={() => onChange(i.key)}>{i.label}</button>
      ))}
    </div>
  )
}

export default function Energy() {
  const { can } = useAuth()
  const [rangeKey, setRangeKey] = useState('bugun')
  const [group, setGroup] = useState('hat')
  const [metric, setMetric] = useState('energy_kwh')
  const range = useMemo(() => rangeOf(rangeKey), [rangeKey])
  // Bitiş yalnızca 'Dün' için sabit; diğerlerinde API 'şimdi'yi kullanır, böylece periyodik yenileme güncel kalır
  const path = `/api/v1/cost?from=${range.from.toISOString()}${rangeKey === 'dun' ? `&to=${range.to.toISOString()}` : ''}&bucket=${range.bucket}`
  const { data, error } = useApi(path, rangeKey === 'dun' ? 0 : 60000)
  const { data: machines } = useApi('/api/v1/machines')
  const { data: tariff } = useApi('/api/v1/tariff')

  const machineInfo = useMemo(() => Object.fromEntries((machines || []).map((m) => [m.id, m])), [machines])
  const lineNames = useMemo(() => Object.fromEntries((machines || []).map((m) => [m.line_id, m.line_name])), [machines])
  const periodNames = useMemo(() => Object.fromEntries((tariff?.periods || []).map((p) => [p.id, p.name])), [tariff])

  const { rows, keys, byMachine } = useMemo(() => {
    const byBucket = {}
    const keyTotals = {}
    const byMachine = {}
    for (const p of data?.points || []) {
      const key = group === 'hat' ? machineInfo[p.machine_id]?.line_id || 'diger'
        : group === 'makine' ? p.machine_id : p.period
      const t = Date.parse(p.bucket)
      const v = p[metric] || 0
      byBucket[t] ||= { t }
      byBucket[t][key] = (byBucket[t][key] || 0) + v
      keyTotals[key] = (keyTotals[key] || 0) + v
      const m = (byMachine[p.machine_id] ||= { energy: 0, cost: 0, unpriced: 0 })
      m.energy += p.energy_kwh || 0
      m.cost += p.cost || 0
      m.unpriced += p.unpriced_kwh || 0
    }
    const order = group === 'hat' ? ['hat1', 'hat2', 'yardimci', 'diger']
      : group === 'dilim' ? ['gece', 'gunduz', 'puant'] : (machines || []).map((m) => m.id)
    const keys = [...order.filter((k) => k in keyTotals), ...Object.keys(keyTotals).filter((k) => !order.includes(k))]
    return { rows: Object.values(byBucket).sort((a, b) => a.t - b.t), keys, byMachine }
  }, [data, group, metric, machineInfo, machines])

  const t = data?.totals
  const color = (k, i) => (group === 'hat' ? LINE_COLORS[k] || '#9aa4b1' : group === 'dilim' ? PERIOD_COLORS[k] || '#9aa4b1'
    : MACHINE_COLORS[i % MACHINE_COLORS.length])
  const label = (k) => (group === 'hat' ? lineNames[k] || (k === 'diger' ? 'Pasif makineler' : k) : group === 'dilim' ? periodNames[k] || k : k)
  const fmt = (v) => (metric === 'cost' ? tl(v) : `${num(v, 2)} kWh`)
  const tick = (ts) => (range.bucket === 'gun'
    ? new Date(ts).toLocaleDateString('tr-TR', { day: '2-digit', month: '2-digit' }) : hm(ts))
  const unpriced = t?.unpriced_kwh > 0.005

  return (
    <div className="page">
      <div className="page-head">
        <h1>Enerji ve maliyet</h1>
        <Tabs items={RANGES} value={rangeKey} onChange={setRangeKey} />
      </div>
      {error && <div className="form-error">{error}</div>}
      {tariff && !tariff.complete && (
        <div className="form-warn">
          Bazı tarife dilimlerinin birim fiyatı tanımlanmamış; maliyet eksik hesaplanır.{' '}
          {can('tarife_yonet') ? <Link className="link" to="/yonetim/tarife">Fiyatları tanımla</Link> : 'Yöneticinize başvurun.'}
        </div>
      )}
      {unpriced && tariff?.complete && (
        <div className="form-warn">
          Bu aralıkta {num(t.unpriced_kwh, 1)} kWh enerji, fiyatın geçerli olmadığı bir döneme düşüyor ve maliyete dahil edilmedi.
        </div>
      )}

      <div className="kpis">
        <Kpi label="Toplam enerji" value={num(t?.energy_kwh, 1)} unit="kWh" sub={RANGES.find((r) => r.key === rangeKey).label} />
        {t && !t.energy_kwh ? (
          <Kpi label="Toplam maliyet" value={tl(0)} sub="Bu aralıkta tüketim yok" tone="muted" />
        ) : (
          <Kpi label="Toplam maliyet" value={tl(t?.cost)} sub={t?.avg_price ? `Ortalama ${tl(t.avg_price)} / kWh` : 'Fiyat tanımlı değil'}
               tone={t?.cost == null ? 'muted' : ''} />
        )}
        {['gunduz', 'puant', 'gece'].map((p) => {
          const v = data?.by_period?.[p]
          const price = tariff?.periods?.find((x) => x.id === p)
          return (
            <Kpi key={p} label={`${periodNames[p] || p} (${price ? `${price.start_local.slice(0, 5)}–${price.end_local.slice(0, 5)}` : ''})`}
                 value={tl(v?.cost)} sub={`${num(v?.energy_kwh, 1)} kWh · ${price?.price ? `${tl(price.price)}/kWh` : 'fiyat yok'}`} />
          )
        })}
      </div>

      <Card title={range.bucket === 'gun' ? 'Günlük tüketim' : 'Saatlik tüketim'} right={
        <div className="filters">
          <Tabs items={GROUPS} value={group} onChange={setGroup} />
          <Tabs items={METRICS} value={metric} onChange={setMetric} />
        </div>
      }>
        <div className="chart">
          <ResponsiveContainer width="100%" height={320}>
            <BarChart data={rows} margin={{ top: 8, right: 16, left: 8, bottom: 0 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis dataKey="t" tickFormatter={tick} tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} width={78}
                     tickFormatter={(v) => (metric === 'cost' ? `₺${num(v, 0)}` : `${num(v, 0)} kWh`)} />
              <Tooltip labelFormatter={(ts) => (range.bucket === 'gun' ? new Date(ts).toLocaleDateString('tr-TR') : `${hm(ts)} saati`)}
                       formatter={(v, n) => [fmt(v), label(n)]} />
              <Legend formatter={label} />
              {keys.map((k, i) => <Bar key={k} dataKey={k} stackId="e" fill={color(k, i)} isAnimationActive={false} />)}
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="muted small">
          Maliyet = Σ (dilimdeki enerji × dilimin o andaki birim fiyatı) — Rapor Denklem 3.8. Dakikalık enerji, yerel saate göre dilime atanır.
        </div>
      </Card>

      <Card title="Makine bazında dağılım">
        <table className="table">
          <thead>
            <tr><th>Makine</th><th>Hat</th><th className="r">Enerji (kWh)</th><th className="r">Maliyet</th><th className="r">Pay</th></tr>
          </thead>
          <tbody>
            {Object.entries(byMachine)
              .sort((a, b) => b[1].energy - a[1].energy)
              .map(([id, v]) => (
                <tr key={id}>
                  <td><Link to={`/makine/${id}`}><b>{id}</b></Link> {machineInfo[id]?.name || <span className="muted">(pasif)</span>}</td>
                  <td>{machineInfo[id]?.line_name || '–'}</td>
                  <td className="r">{num(v.energy, 2)}</td>
                  <td className="r">{v.energy - v.unpriced > 0 ? tl(v.cost) : '–'}</td>
                  <td className="r">{t?.energy_kwh ? `%${num((v.energy / t.energy_kwh) * 100, 1)}` : '–'}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
