export const STATUS = {
  calisiyor: { label: 'Çalışıyor', color: 'var(--ok)' },
  beklemede: { label: 'Beklemede', color: 'var(--warn)' },
  ariza: { label: 'Arıza', color: 'var(--bad)' },
  bakim: { label: 'Bakım', color: 'var(--maint)' },
  kapali: { label: 'Kapalı', color: 'var(--off)' },
}

const nf = (digits) => new Intl.NumberFormat('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits })

export function num(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return '–'
  return nf(digits).format(value)
}

export function pct(value, digits = 1) {
  if (value === null || value === undefined) return '–'
  return `%${nf(digits).format(value * 100)}`
}

export function clock(t) {
  return new Date(t).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function hm(t) {
  return new Date(t).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })
}

export const LINE_COLORS = { hat1: 'var(--m1)', hat2: 'var(--m5)', yardimci: 'var(--m10)' }

export const SEVERITY = {
  kritik: { label: 'Kritik', color: 'var(--bad)', rank: 0 },
  uyari: { label: 'Uyarı', color: 'var(--warn)', rank: 1 },
  bilgi: { label: 'Bilgi', color: 'var(--maint)', rank: 2 },
}

/** Süre: 45 sn, 12 dk, 1 sa 05 dk */
export function duration(seconds) {
  if (seconds === null || seconds === undefined) return '–'
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return `${s} sn`
  if (s < 3600) return `${Math.floor(s / 60)} dk${s % 60 && s < 600 ? ` ${s % 60} sn` : ''}`
  return `${Math.floor(s / 3600)} sa ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} dk`
}

export function dateTime(t) {
  if (!t) return '–'
  const d = new Date(t)
  const dd = String(d.getDate()).padStart(2, '0')
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  return `${dd}.${mm} ${clock(d)}`
}

const tlFmt = new Intl.NumberFormat('tr-TR', { style: 'currency', currency: 'TRY', minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** Türk lirası: ₺1.234,56 */
export function tl(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return '–'
  return tlFmt.format(value)
}

export const SCENARIOS = {
  asiri_yuk: 'Aşırı yük', ariza: 'Arıza', dusuk_guc_faktoru: 'Düşük güç faktörü', uzun_bekleme: 'Uzun bekleme',
  veri_kaybi: 'Veri kaybı', bakim: 'Planlı bakım', bozuk_mesaj: 'Bozuk mesaj', normal: 'Normale dön',
}

export const PERIODS = { gunduz: 'Gündüz', puant: 'Puant', gece: 'Gece' }

export const PERIOD_COLORS = { gunduz: 'var(--warn)', puant: 'var(--bad)', gece: 'var(--maint)' }
