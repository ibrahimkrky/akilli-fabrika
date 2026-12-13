import { useState } from 'react'
import { delJson, postJson, putJson, useApi } from '../../api.js'
import { Confirm, Field, Modal } from '../../components/ui.jsx'
import { useNotify } from '../../notify.jsx'
import { PERIOD_COLORS, tl } from '../../format.js'

const when = (t) => new Date(t).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' })

const hhmm = (t) => (t ? t.slice(0, 5) : '')

function PriceForm({ periods, onClose, onSaved }) {
  const [prices, setPrices] = useState(Object.fromEntries(periods.map((p) => [p.id, p.price ? String(p.price) : ''])))
  const [when, setWhen] = useState('simdi')
  const [validFrom, setValidFrom] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function save(e) {
    e.preventDefault()
    setError(null)
    // Yalnızca değişen dilimler yeni sürüm olarak kaydedilir
    const changed = Object.fromEntries(periods
      .filter((p) => prices[p.id] !== '' && Number(prices[p.id].replace(',', '.')) !== p.price)
      .map((p) => [p.id, Number(prices[p.id].replace(',', '.'))]))
    if (!Object.keys(changed).length) {
      setError('Değişen fiyat yok')
      return
    }
    setBusy(true)
    try {
      await postJson('/api/v1/tariff/prices', {
        prices: changed,
        valid_from: when === 'tarih' && validFrom ? new Date(validFrom).toISOString() : null,
      })
      onSaved()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <Modal title="Yeni birim fiyat" onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="price-form" disabled={busy}>Kaydet</button>
      </>
    }>
      <form id="price-form" className="form-grid" onSubmit={save}>
        {periods.map((p) => (
          <Field key={p.id} label={`${p.name} (${hhmm(p.start_local)}–${hhmm(p.end_local)}) TL/kWh`}
                 hint={p.price ? `Şu an ${tl(p.price)}` : 'Henüz tanımlanmamış'}>
            <input inputMode="decimal" value={prices[p.id]} placeholder="ör. 2,85"
                   onChange={(e) => setPrices({ ...prices, [p.id]: e.target.value })} />
          </Field>
        ))}
        <Field label="Geçerlilik">
          <select value={when} onChange={(e) => setWhen(e.target.value)}>
            <option value="simdi">Hemen</option>
            <option value="tarih">Belirli bir tarihten itibaren</option>
          </select>
        </Field>
        {when === 'tarih' && (
          <Field label="Başlangıç (yerel saat)" hint="Geçmiş tarih: o andan sonraki maliyetler yeniden hesaplanır (ör. fatura düzeltmesi)">
            <input type="datetime-local" value={validFrom} onChange={(e) => setValidFrom(e.target.value)} required />
          </Field>
        )}
        <div className="muted small span2">
          Fiyat değişikliği yeni bir sürüm olarak eklenir. Önceki dönemlerin maliyeti eski fiyatla hesaplanmaya devam eder.
        </div>
        {error && <div className="form-error span2">{error}</div>}
      </form>
    </Modal>
  )
}

function PeriodsForm({ periods, onClose, onSaved }) {
  const [rows, setRows] = useState(periods.map((p) => ({ id: p.id, name: p.name, start_local: hhmm(p.start_local), end_local: hhmm(p.end_local) })))
  const [error, setError] = useState(null)
  const set = (i, k, v) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)))
  async function save(e) {
    e.preventDefault()
    setError(null)
    try {
      await putJson('/api/v1/tariff/periods', rows)
      onSaved()
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <Modal title="Tarife dilim saatleri" onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="periods-form">Kaydet</button>
      </>
    }>
      <form id="periods-form" onSubmit={save}>
        <table className="table">
          <thead><tr><th>Dilim</th><th>Başlangıç</th><th>Bitiş</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.id}>
                <td><input value={r.name} onChange={(e) => set(i, 'name', e.target.value)} required /></td>
                <td><input type="time" value={r.start_local} onChange={(e) => set(i, 'start_local', e.target.value)} required /></td>
                <td><input type="time" value={r.end_local} onChange={(e) => set(i, 'end_local', e.target.value)} required /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="form-warn">
          Dilimler 24 saati boşluksuz ve çakışmasız kapsamalıdır. Dilim saatleri sürümlenmez: değişiklik geçmiş maliyetlerin
          hesabını da etkiler. Rapordaki üç zamanlı tarife: Gündüz 06–17, Puant 17–22, Gece 22–06.
        </div>
        {error && <div className="form-error">{error}</div>}
      </form>
    </Modal>
  )
}

export default function Tariff() {
  const { data, error, reload } = useApi('/api/v1/tariff')
  const [modal, setModal] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const periods = data?.periods || []
  const names = Object.fromEntries(periods.map((p) => [p.id, p.name]))
  const now = Date.now()
  const notify = useNotify()
  const done = () => { setModal(null); reload(); notify.ok('Tarife güncellendi') }

  return (
    <>
      <div className="toolbar">
        <span className="muted small">Birim fiyatlar Türk lirası / kWh (vergiler dahil tutarı girin). Saatler Türkiye saatine göredir.</span>
        <div className="filters">
          <button className="btn" onClick={() => setModal('periods')} disabled={!data}>Dilim saatleri</button>
          <button className="btn primary" onClick={() => setModal('price')} disabled={!data}>Yeni fiyat</button>
        </div>
      </div>
      {error && <div className="form-error">{error}</div>}

      <div className="tariff-periods">
        {periods.map((p) => (
          <div key={p.id} className="tariff-period" style={{ '--c': PERIOD_COLORS[p.id] || 'var(--accent)' }}>
            <div className="muted">{p.name}</div>
            <div className="tariff-hours">{hhmm(p.start_local)}–{hhmm(p.end_local)}</div>
            <div className="kpi-value">{p.price ? tl(p.price) : '–'}<span className="kpi-unit">/kWh</span></div>
            <div className="muted small">{p.price_valid_from ? `Geçerlilik: ${when(p.price_valid_from)}` : 'Fiyat tanımlanmamış'}</div>
          </div>
        ))}
      </div>

      <h2 className="section-title">Fiyat geçmişi</h2>
      {data && !data.history.length && <p className="empty">Henüz fiyat girilmedi.</p>}
      {data?.history.length > 0 && (
        <table className="table">
          <thead><tr><th>Geçerlilik başlangıcı</th><th>Dilim</th><th className="r">Birim fiyat</th><th>Giren</th><th /></tr></thead>
          <tbody>
            {data.history.map((h) => (
              <tr key={h.id}>
                <td>
                  {when(h.valid_from)}
                  {Date.parse(h.valid_from) > now && <span className="pill on" style={{ marginLeft: 8 }}>Planlı</span>}
                </td>
                <td>{names[h.period_id] || h.period_id}</td>
                <td className="r">{tl(h.price)}</td>
                <td>{h.created_by_name || <span className="muted">kurulum</span>}</td>
                <td className="actions"><button className="link danger" onClick={() => setDeleting(h)}>Sil</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {modal === 'price' && <PriceForm periods={periods} onClose={() => setModal(null)} onSaved={done} />}
      {modal === 'periods' && <PeriodsForm periods={periods} onClose={() => setModal(null)} onSaved={done} />}
      {deleting && (
        <Confirm title="Fiyat kaydını sil" danger confirmLabel="Sil"
                 message={`${names[deleting.period_id]} için ${when(deleting.valid_from)} tarihli ${tl(deleting.price)} fiyatı silinsin mi? O dönemin maliyeti bir önceki fiyatla hesaplanır.`}
                 onClose={() => setDeleting(null)}
                 onConfirm={async () => { await delJson(`/api/v1/tariff/prices/${deleting.id}`); setDeleting(null); reload() }}
                 done="Fiyat kaydı silindi" />
      )}
    </>
  )
}
