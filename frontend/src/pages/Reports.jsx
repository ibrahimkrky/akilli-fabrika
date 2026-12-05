import { useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ApiError, getJson, useApi } from '../api.js'
import { Card, Field, Kpi } from '../components/ui.jsx'
import { duration, num, pct, tl } from '../format.js'

/** FR-11: geçmiş veri, tarih aralığı ve çözünürlük seçilerek sorgulanır; rapor CSV veya PDF indirilir. */

const pad = (n) => String(n).padStart(2, '0')
const isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const parseDate = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)

function presetRange(key) {
  const today = new Date()
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  switch (key) {
    case 'dun': return [addDays(t, -1), addDays(t, -1)]
    case '7g': return [addDays(t, -6), t]
    case 'ay': return [new Date(t.getFullYear(), t.getMonth(), 1), t]
    case 'gecen_ay': return [new Date(t.getFullYear(), t.getMonth() - 1, 1), new Date(t.getFullYear(), t.getMonth(), 0)]
    default: return [t, t]
  }
}
const PRESETS = [
  { key: 'bugun', label: 'Bugün' }, { key: 'dun', label: 'Dün' }, { key: '7g', label: 'Son 7 gün' },
  { key: 'ay', label: 'Bu ay' }, { key: 'gecen_ay', label: 'Geçen ay' },
]

function fmt(value, col) {
  if (value === null || value === undefined || value === '') return '–'
  switch (col.kind) {
    case 'zaman': {
      const d = new Date(value)
      return `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`
    }
    case 'tarih': return new Date(value).toLocaleDateString('tr-TR')
    case 'sayi': return num(value, col.digits)
    case 'tl': return tl(value)
    case 'yuzde': return pct(value)
    case 'sure': return duration(value)
    default: return String(value)
  }
}
const NUMERIC = ['sayi', 'tl', 'yuzde', 'sure']

/** Gece yarısında biten aralık o günün 24:00'ü olarak yazılır (ertesi günün 00:00'ı yerine). */
function periodText(from, to) {
  const end = new Date(to)
  const endText = end.getHours() === 0 && end.getMinutes() === 0
    ? `${fmt(new Date(end - 60000), { kind: 'tarih' })} 24:00` : fmt(to, { kind: 'zaman' })
  return `${fmt(from, { kind: 'zaman' })} – ${endText}`
}

function ReportTable({ table, limit }) {
  const rows = limit ? table.rows.slice(0, limit) : table.rows
  return (
    <Card title={table.title} right={<span className="muted small">{table.total} satır</span>}>
      {table.rows.length === 0 ? <p className="empty">Bu aralıkta kayıt yok.</p> : (
        <div className="table-scroll">
          <table className="table compact">
            <thead>
              <tr>{table.columns.map((c) => <th key={c.key} className={NUMERIC.includes(c.kind) ? 'r' : ''}>{c.label}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {table.columns.map((c) => (
                    <td key={c.key} className={NUMERIC.includes(c.kind) ? 'r' : ''}>{fmt(r[c.key], c)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {table.total > rows.length && (
        <div className="muted small">İlk {rows.length} satır gösteriliyor; tüm {table.total} satır CSV dosyasındadır.</div>
      )}
      {table.note && <div className="muted small">{table.note}</div>}
    </Card>
  )
}

/** Dosyayı indirir; hata olursa sunucunun Türkçe açıklamasını döndürür. */
async function download(url) {
  const res = await fetch(url, { credentials: 'same-origin' })
  if (res.status === 401) window.dispatchEvent(new Event('oturum-bitti'))
  if (!res.ok) {
    const data = res.headers.get('content-type')?.includes('json') ? await res.json() : null
    throw new ApiError(res.status, data?.detail || `${res.status} ${res.statusText}`)
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') || '')?.[1] || 'rapor'
  const blob = await res.blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 10000)
}

export default function Reports() {
  const { data: catalog, error: catalogError } = useApi('/api/v1/reports')
  const { data: machines } = useApi('/api/v1/machines')
  const [kind, setKind] = useState('enerji')
  const [resolution, setResolution] = useState('')
  const [[fromDate, toDate], setDates] = useState(() => presetRange('bugun').map(isoDate))
  const [machine, setMachine] = useState('')
  const [csvFormat, setCsvFormat] = useState('excel')
  const [report, setReport] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null)

  const spec = catalog?.find((k) => k.id === kind)
  useEffect(() => {
    if (spec) setResolution(spec.default_resolution)
    setReport(null)
  }, [spec])
  const res = spec?.resolutions.find((r) => r.id === resolution)

  // Seçilen günler yerel saatle [başlangıç 00:00, bitiş + 1 gün 00:00)
  const range = useMemo(() => {
    if (!fromDate || !toDate) return null
    const from = parseDate(fromDate)
    const to = addDays(parseDate(toDate), 1)
    return { from, to, days: Math.round((to - from) / 864e5) }
  }, [fromDate, toDate])

  let problem = null
  if (!range) problem = 'Tarih aralığı seçin'
  else if (range.days < 1) problem = 'Bitiş tarihi başlangıçtan önce olamaz'
  else if (res && range.days > res.max_days) {
    problem = `${res.label} çözünürlükte en fazla ${res.max_days} günlük aralık seçilebilir; aralığı daraltın veya çözünürlüğü büyütün`
  }

  const url = (format) => {
    const q = new URLSearchParams({ from: range.from.toISOString(), to: range.to.toISOString(), bicim: format })
    if (resolution) q.set('cozunurluk', resolution)
    if (machine && spec?.machine_filter) q.set('makine', machine)
    if (format === 'csv') q.set('csv_bicimi', csvFormat)
    return `/api/v1/reports/${kind}?${q}`
  }

  async function run(format) {
    setError(null)
    setBusy(format)
    try {
      if (format === 'json') setReport(await getJson(url('json')))
      else await download(url(format))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(null)
    }
  }

  const chart = report?.chart && report.chart.labels.map((l, i) => ({ l, v: report.chart.values[i] }))

  return (
    <div className="page">
      <div className="page-head"><h1>Raporlar</h1></div>
      {catalogError && <div className="form-error">{catalogError}</div>}

      <Card>
        <div className="report-types">
          {(catalog || []).map((k) => (
            <button key={k.id} className={`report-type ${k.id === kind ? 'active' : ''}`} onClick={() => setKind(k.id)}
                    aria-pressed={k.id === kind} aria-label={`${k.title}: ${k.description}`}>
              <b>{k.title.replace(' raporu', '')}</b>
              <span>{k.description}</span>
            </button>
          ))}
        </div>

        <div className="report-form">
          <Field label="Hazır aralık">
            <div className="tabs">
              {PRESETS.map((p) => (
                <button key={p.key} type="button"
                        className={presetRange(p.key).map(isoDate).join() === [fromDate, toDate].join() ? 'active' : ''}
                        onClick={() => { setDates(presetRange(p.key).map(isoDate)); setReport(null) }}>{p.label}</button>
              ))}
            </div>
          </Field>
          <Field label="Başlangıç">
            <input type="date" value={fromDate} max={toDate} onChange={(e) => setDates([e.target.value, toDate])} />
          </Field>
          <Field label="Bitiş (dahil)">
            <input type="date" value={toDate} min={fromDate} onChange={(e) => setDates([fromDate, e.target.value])} />
          </Field>
          {spec && spec.resolutions.length > 1 && (
            <Field label="Çözünürlük" hint={res ? `En fazla ${res.max_days} gün` : null}>
              <select value={resolution} onChange={(e) => setResolution(e.target.value)}>
                {spec.resolutions.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
              </select>
            </Field>
          )}
          {spec?.machine_filter && (
            <Field label="Makine">
              <select value={machine} onChange={(e) => setMachine(e.target.value)}>
                <option value="">Tümü</option>
                {(machines || []).map((m) => <option key={m.id} value={m.id}>{m.id} · {m.name}</option>)}
              </select>
            </Field>
          )}
          <Field label="CSV biçimi" hint={csvFormat === 'excel' ? '; ayraç, ondalık virgül' : ', ayraç, ondalık nokta'}>
            <select value={csvFormat} onChange={(e) => setCsvFormat(e.target.value)}>
              <option value="excel">Excel (Türkçe)</option>
              <option value="standart">Standart</option>
            </select>
          </Field>
        </div>

        {(problem || error) && <div className="form-error">{problem || error}</div>}
        <div className="report-actions">
          <button className="btn primary" disabled={!!problem || !!busy || !spec} onClick={() => run('json')}>
            {busy === 'json' ? 'Sorgulanıyor…' : 'Sorgula'}
          </button>
          <button className="btn" disabled={!!problem || !!busy || !spec} onClick={() => run('csv')}>
            {busy === 'csv' ? 'Hazırlanıyor…' : 'CSV indir'}
          </button>
          <button className="btn" disabled={!!problem || !!busy || !spec} onClick={() => run('pdf')}>
            {busy === 'pdf' ? 'Hazırlanıyor…' : 'PDF indir'}
          </button>
          <span className="muted small">
            CSV ayrıntı tablosunu (her satır bir kayıt), PDF özet göstergeleri, grafiği ve tabloları içerir.
          </span>
        </div>
      </Card>

      {report && (
        <>
          <div className="report-head">
            <h2>{report.title}</h2>
            <span className="muted small">
              {periodText(report.from, report.to)}
              {report.resolution && ` · Çözünürlük: ${report.resolution}`}
              {report.filters.map((f) => ` · ${f.label}: ${f.value}`)}
            </span>
          </div>
          <div className="kpis">
            {report.kpis.map((k) => <Kpi key={k.label} label={k.label} value={k.value} />)}
          </div>
          {report.notes.map((n) => <div key={n} className="muted small">{n}</div>)}
          {chart?.length > 0 && (
            <Card title={report.chart.title}>
              <div className="chart">
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={chart} margin={{ top: 8, right: 16, left: 8, bottom: 0 }}>
                    <CartesianGrid stroke="var(--grid)" vertical={false} />
                    <XAxis dataKey="l" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} width={60} tickFormatter={(v) => num(v, 0)} />
                    <Tooltip formatter={(v) => [`${num(v, 1)} ${report.chart.unit}`, '']} separator="" />
                    <Bar dataKey="v" fill="var(--accent)" maxBarSize={56} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          )}
          {report.summary.map((t) => <ReportTable key={t.title} table={t} limit={100} />)}
          {report.detail && <ReportTable table={report.detail} limit={100} />}
        </>
      )}
    </div>
  )
}
