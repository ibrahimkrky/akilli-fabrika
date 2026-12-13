import { useState } from 'react'
import { delJson, postJson, useApi } from '../../api.js'
import { Confirm, Field, Modal } from '../../components/ui.jsx'
import { useNotify } from '../../notify.jsx'

const DAYS = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']
const DAY_NAMES = ['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar']
const COLORS = ['var(--maint)', 'var(--warn)', 'var(--pink)', 'var(--accent)', 'var(--bad)', 'var(--purple)']
const STATUS = { gecerli: ['Geçerli', 'on'], planli: ['Planlı', 'on'], gecmis: ['Geçmiş', 'off'] }

const minutes = (t) => { const [h, m] = t.split(':').map(Number); return h * 60 + m }
const duration = (s) => { const d = minutes(s.end) - minutes(s.start); return d > 0 ? d : d + 1440 }
const dateTr = (d) => new Date(`${d}T00:00:00`).toLocaleDateString('tr-TR')
const dayList = (wd) => (wd.length === 7 ? 'Her gün'
  : wd.join(',') === '1,2,3,4,5' ? 'Hafta içi'
  : wd.join(',') === '6,7' ? 'Hafta sonu'
  : wd.map((d) => DAYS[d - 1]).join(', '))
const hours = (s) => `${s.start}–${s.end}`
const weeklyHours = (shifts) => shifts.reduce((a, s) => a + (duration(s) * s.weekdays.length) / 60, 0)

/** Haftalık ızgara: her gün bir satır, vardiyalar 24 saatlik şeritte; gece yarısını geçen kısım ertesi güne taşar. */
function WeekGrid({ shifts }) {
  const bars = Array.from({ length: 7 }, () => [])
  shifts.forEach((s, i) => {
    for (const wd of s.weekdays) {
      const start = minutes(s.start)
      const end = start + duration(s)
      bars[wd - 1].push({ i, s, from: start, to: Math.min(end, 1440) })
      if (end > 1440) bars[wd % 7].push({ i, s, from: 0, to: end - 1440, cont: true })
    }
  })
  return (
    <div className="week-grid" role="table" aria-label="Haftalık vardiya planı">
      <div className="week-row week-axis" role="row">
        <span />
        <div className="week-track">{[0, 6, 12, 18, 24].map((h) => <span key={h} style={{ left: `${(h / 24) * 100}%` }}>{String(h).padStart(2, '0')}</span>)}</div>
      </div>
      {bars.map((list, d) => (
        <div key={d} className="week-row" role="row">
          <span className="week-day" role="rowheader">{DAYS[d]}</span>
          <div className="week-track" role="cell">
            {!list.length && <span className="muted small week-empty">Vardiya yok</span>}
            {list.map((b, k) => (
              <div key={k} className="week-bar" title={`${b.s.name} ${hours(b.s)}${b.cont ? ` (${DAY_NAMES[(d + 6) % 7]} başlayan)` : ''}`}
                   style={{ left: `${(b.from / 1440) * 100}%`, width: `${((b.to - b.from) / 1440) * 100}%`, '--c': COLORS[b.i % COLORS.length] }}>
                {!b.cont && b.to - b.from >= 180 && <span>{b.s.name}</span>}
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function PlanForm({ base, today, onClose, onSaved }) {
  const [rows, setRows] = useState(base.map((s) => ({ ...s, weekdays: [...s.weekdays] })))
  const [validFrom, setValidFrom] = useState(today)
  const [note, setNote] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (i, k, v) => { setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r))); setError(null) }
  const toggle = (i, d) => {
    const wd = rows[i].weekdays
    set(i, 'weekdays', wd.includes(d) ? wd.filter((x) => x !== d) : [...wd, d].sort())
    setError(null)
  }

  async function save(e) {
    e.preventDefault()
    setError(null)
    if (rows.some((r) => !r.weekdays.length)) {
      setError('Her vardiya için en az bir gün seçin')
      return
    }
    setBusy(true)
    try {
      await postJson('/api/v1/shifts/calendar', {
        valid_from: validFrom, note: note || null,
        // <input type="time"> 24:00 kabul etmez: gün sonunda biten vardiya 00:00 ile girilir
        shifts: rows.map((r) => ({ name: r.name, start: r.start, end: r.end === '00:00' && r.start !== '00:00' ? '24:00' : r.end, weekdays: r.weekdays })),
      })
      onSaved()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const preview = rows.filter((r) => r.start && r.end && r.weekdays.length)
  return (
    <Modal title="Yeni vardiya planı" onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="plan-form" disabled={busy}>Kaydet</button>
      </>
    }>
      <form id="plan-form" onSubmit={save}>
        <div className="form-grid">
          <Field label="Geçerlilik başlangıcı" hint="Bugün ya da ileri bir tarih (yerel gün)">
            <input type="date" value={validFrom} min={today} onChange={(e) => setValidFrom(e.target.value)} required />
          </Field>
          <Field label="Not (isteğe bağlı)">
            <input value={note} maxLength={200} placeholder="ör. Yaz dönemi planı" onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
        <table className="table compact shift-edit">
          <thead><tr><th>Ad</th><th>Başlangıç</th><th>Bitiş</th><th>Günler</th><th /></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                <td><input value={r.name} maxLength={40} onChange={(e) => set(i, 'name', e.target.value)} required aria-label="Vardiya adı" /></td>
                <td><input type="time" value={r.start} onChange={(e) => set(i, 'start', e.target.value)} required aria-label={`${r.name} başlangıç`} /></td>
                <td><input type="time" value={r.end === '24:00' ? '00:00' : r.end} onChange={(e) => set(i, 'end', e.target.value)} required aria-label={`${r.name} bitiş`} /></td>
                <td>
                  <div className="day-toggles">
                    {DAYS.map((d, k) => (
                      <button type="button" key={d} className={r.weekdays.includes(k + 1) ? 'on' : ''} aria-pressed={r.weekdays.includes(k + 1)}
                              aria-label={`${r.name} ${DAY_NAMES[k]}`} onClick={() => toggle(i, k + 1)}>{d}</button>
                    ))}
                  </div>
                </td>
                <td className="actions">
                  <button type="button" className="link danger" disabled={rows.length === 1}
                          onClick={() => setRows(rows.filter((_, j) => j !== i))}>Çıkar</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button type="button" className="btn" disabled={rows.length >= 12}
                onClick={() => setRows([...rows, { name: '', start: '08:00', end: '16:00', weekdays: [1, 2, 3, 4, 5] }])}>Vardiya ekle</button>
        <h3 className="section-title">Önizleme</h3>
        <WeekGrid shifts={preview} />
        <div className="muted small" style={{ marginTop: 8 }}>
          Haftalık planlı süre: {weeklyHours(preview).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} saat.
          Bitiş başlangıçtan küçükse vardiya ertesi gün biter (ör. 22:00–06:00); gün sonu için 00:00 girin.
          Günler vardiyanın başladığı günlerdir. Aynı saatte iki vardiya olamaz.
        </div>
        <div className="form-warn" style={{ marginTop: 8 }}>
          Plan yeni bir sürüm olarak eklenir; seçilen tarihten önceki vardiyalar ve raporları eski planla kalır.
          Süren vardiya planın geçerli olduğu gün değişebilir: üretim sayaçları yeni vardiyanın başında sıfırlanır.
        </div>
        {error && <div className="form-error">{error}</div>}
      </form>
    </Modal>
  )
}

function HolidayForm({ today, onClose, onSaved }) {
  const [day, setDay] = useState(today)
  const [name, setName] = useState('')
  const [error, setError] = useState(null)
  async function save(e) {
    e.preventDefault()
    setError(null)
    try {
      await postJson('/api/v1/shifts/holidays', { day, name })
      onSaved()
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <Modal title="Çalışılmayan gün" onClose={onClose} footer={
      <>
        <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" form="holiday-form">Kaydet</button>
      </>
    }>
      <form id="holiday-form" className="form-grid" onSubmit={save}>
        <Field label="Gün"><input type="date" value={day} min={today} onChange={(e) => setDay(e.target.value)} required /></Field>
        <Field label="Açıklama"><input value={name} minLength={2} maxLength={80} placeholder="ör. Yılbaşı" onChange={(e) => setName(e.target.value)} required /></Field>
        <div className="muted small span2">O gün başlayan vardiya olmaz. Önceki günden taşan gece vardiyası olduğu gibi tamamlanır.</div>
        {error && <div className="form-error span2">{error}</div>}
      </form>
    </Modal>
  )
}

export default function ShiftCalendar({ canEdit }) {
  const { data, error, reload } = useApi('/api/v1/shifts/calendar')
  const [modal, setModal] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const versions = data?.versions || []
  const current = versions.find((v) => v.status === 'gecerli')
  const planned = versions.filter((v) => v.status === 'planli').at(-1)   // en yakın planlı sürüm
  const notify = useNotify()
  const done = () => { setModal(null); reload(); notify.ok('Vardiya takvimi güncellendi') }
  const upcomingHolidays = (data?.holidays || []).filter((h) => h.day >= data.today)

  return (
    <>
      <div className="toolbar">
        <span className="muted small">Saatler yerel saattir ({data?.timezone}). Vardiyalar OEE, raporlar ve “vardiya içinde” alarmları için kullanılır.</span>
        {canEdit && (
          <div className="filters">
            <button className="btn" onClick={() => setModal('holiday')} disabled={!data}>Çalışılmayan gün</button>
            <button className="btn primary" onClick={() => setModal('plan')} disabled={!current}>Yeni plan</button>
          </div>
        )}
      </div>
      {error && <div className="form-error">{error}</div>}

      {current && (
        <div className="shift-current">
          <div>
            <h2 className="section-title">Geçerli plan</h2>
            <div className="muted small">{current.valid_from > '2000-01-01' ? `${dateTr(current.valid_from)} tarihinden beri geçerli` : 'Kurulumdan beri geçerli'}</div>
            <table className="table compact">
              <thead><tr><th>Vardiya</th><th>Saat</th><th>Günler</th><th className="r">Süre</th></tr></thead>
              <tbody>
                {current.shifts.map((s, i) => (
                  <tr key={s.name}>
                    <td><span className="swatch" style={{ background: COLORS[i % COLORS.length] }} />{s.name}</td>
                    <td>{hours(s)}</td><td>{dayList(s.weekdays)}</td>
                    <td className="r">{(duration(s) / 60).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} sa</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="muted small">Haftalık planlı süre: {weeklyHours(current.shifts).toLocaleString('tr-TR', { maximumFractionDigits: 1 })} saat</div>
            {planned && <div className="form-warn" style={{ marginTop: 8 }}>{dateTr(planned.valid_from)} tarihinde yeni plan devreye girecek.</div>}
          </div>
          <WeekGrid shifts={current.shifts} />
        </div>
      )}

      <h2 className="section-title">Önümüzdeki 7 gün</h2>
      {data && !data.upcoming.length && <p className="empty">Önümüzdeki 7 günde vardiya yok.</p>}
      <div className="upcoming-shifts">
        {data?.upcoming.map((w) => <span key={w.start} className="chip">{w.label}</span>)}
      </div>

      <h2 className="section-title">Çalışılmayan günler</h2>
      {data && !upcomingHolidays.length && <p className="empty">İleri tarihli çalışılmayan gün yok.</p>}
      {upcomingHolidays.length > 0 && (
        <table className="table compact">
          <thead><tr><th>Gün</th><th>Açıklama</th><th>Giren</th><th /></tr></thead>
          <tbody>
            {upcomingHolidays.map((h) => (
              <tr key={h.day}>
                <td>{dateTr(h.day)} {DAY_NAMES[(new Date(`${h.day}T00:00:00`).getDay() + 6) % 7]}</td>
                <td>{h.name}</td><td>{h.created_by_name}</td>
                <td className="actions">{canEdit && <button className="link danger" onClick={() => setDeleting({ holiday: h })}>Sil</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h2 className="section-title">Plan sürümleri</h2>
      <table className="table compact">
        <thead><tr><th>Geçerlilik</th><th>Durum</th><th>Vardiyalar</th><th>Not</th><th>Giren</th><th /></tr></thead>
        <tbody>
          {versions.map((v) => (
            <tr key={v.id}>
              <td>{v.valid_from > '2000-01-01' ? dateTr(v.valid_from) : 'Kurulum'}</td>
              <td><span className={`pill ${STATUS[v.status][1]}`}>{STATUS[v.status][0]}</span></td>
              <td>{v.shifts.map((s) => `${s.name} ${hours(s)} (${dayList(s.weekdays)})`).join(' · ')}</td>
              <td>{v.note}</td>
              <td>{v.created_by_name || <span className="muted">kurulum</span>}</td>
              <td className="actions">
                {canEdit && v.status === 'planli' && <button className="link danger" onClick={() => setDeleting({ version: v })}>Sil</button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {modal === 'plan' && <PlanForm base={(planned || current).shifts} today={data.today} onClose={() => setModal(null)} onSaved={done} />}
      {modal === 'holiday' && <HolidayForm today={data.today} onClose={() => setModal(null)} onSaved={done} />}
      {deleting?.version && (
        <Confirm title="Planlı sürümü sil" danger confirmLabel="Sil"
                 message={`${dateTr(deleting.version.valid_from)} tarihinden geçerli plan silinsin mi? O tarihten sonra bir önceki plan geçerli kalır.`}
                 onClose={() => setDeleting(null)}
                 onConfirm={async () => { await delJson(`/api/v1/shifts/calendar/${deleting.version.id}`); setDeleting(null); reload() }}
                 done="Planlı sürüm silindi" />
      )}
      {deleting?.holiday && (
        <Confirm title="Çalışılmayan günü sil" danger confirmLabel="Sil"
                 message={`${dateTr(deleting.holiday.day)} (${deleting.holiday.name}) yeniden çalışma günü olsun mu?`}
                 onClose={() => setDeleting(null)}
                 onConfirm={async () => { await delJson(`/api/v1/shifts/holidays/${deleting.holiday.day}`); setDeleting(null); reload() }}
                 done="Çalışılmayan gün silindi" />
      )}
    </>
  )
}
