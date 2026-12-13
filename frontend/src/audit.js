import { duration, num, PERIODS, SCENARIOS, SEVERITY, tl } from './format.js'

/**
 * Değişiklik kaydını okunur hâle getirir: alan adları Türkçe etikete, kodlar (rol, hat, önem, dilim)
 * adlarına, sayılar birimleriyle Türkçe biçime çevrilir.
 */

export const ACTIONS = {
  olustur: 'Oluşturdu', guncelle: 'Güncelledi', pasiflestir: 'Pasifleştirdi', etkinlestir: 'Etkinleştirdi',
  parola: 'Parolasını değiştirdi', parola_sifirla: 'Parola sıfırladı', giris: 'Oturum açtı',
  fiyat_ekle: 'Fiyat ekledi', fiyat_sil: 'Fiyat sildi', ekle: 'Ekledi', sil: 'Sildi', baslat: 'Başlattı',
}

export const ENTITIES = {
  makine: 'Makine', hat: 'Hat', kullanici: 'Kullanıcı', alarm_kurali: 'Alarm kuralı', tarife: 'Tarife',
  vardiya: 'Vardiya', senaryo: 'Senaryo',
}

// Kayıtta tutulan ama kullanıcıya anlamı olmayan alanlar
const HIDDEN = new Set(['id', 'updated_at', 'created_at', 'last_login_at', 'active_machines', 'period_id', 'valid_from'])

const WEEKDAYS = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']

const onOff = (yes, no) => (v) => (v ? yes : no)
const kw = (v) => `${num(v, 1)} kW`

/** Alan → [etiket, biçimlendirici]. Biçimlendirici (değer, sözlükler) alır. */
const FIELDS = {
  name: ['Ad'],
  full_name: ['Ad soyad'],
  email: ['E-posta'],
  role_id: ['Rol', (v, d) => d.roles[v] || v],
  is_active: ['Durum', onOff('Etkin', 'Pasif')],
  is_production: ['Tür', onOff('Üretim', 'Yardımcı')],
  line_id: ['Hat', (v, d) => d.lines[v] || v],
  line_order: ['Hattaki sıra'],
  nominal_kw: ['Nominal güç', kw],
  idle_ratio: ['Boşta güç oranı', (v) => `%${num(v * 100, 0)}`],
  ideal_cycle_s: ['İdeal çevrim süresi', (v) => `${num(v, 1)} sn`],
  enabled: ['Kural', onOff('Açık', 'Kapalı')],
  severity: ['Önem', (v) => SEVERITY[v]?.label || v],
  duration_s: ['Bekleme süresi', (v) => duration(v)],
  open_threshold: ['Açılma eşiği', (v, d) => (d.pctRule ? `%${num(v * 100, 0)}` : num(v, 2))],
  close_threshold: ['Kapanma eşiği', (v, d) => (d.pctRule ? `%${num(v * 100, 0)}` : num(v, 2))],
  description: ['Açıklama'],
  silinen_olcum: ['Silinen ölçüm', (v) => `${num(v, 0)} kayıt`],
  makine: ['Makine', (v) => (v === 'tümü' ? 'Tüm makineler' : v)],
  sure_s: ['Süre', (v) => (v ? duration(v) : 'Varsayılan')],
  ad: ['Açıklama'],
  not: ['Not'],
  vardiyalar: ['Vardiyalar', (v) => v.map(shiftText).join('; ')],
  price: ['Fiyat', (v) => `${tl(v)}/kWh`],
  kaynak: ['Kaynak'],
}

function shiftText(s) {
  const days = (s.weekdays || []).map((d) => WEEKDAYS[d - 1]).join(', ')
  return `${s.name} ${s.start}–${s.end}${days ? ` (${days})` : ''}`
}

/** Tarife kayıtlarında dilim adları alan olarak gelir: fiyat (sayı) ya da saat aralığı (metin) */
function fieldOf(entity, key) {
  if (entity === 'tarife' && PERIODS[key]) {
    return [`${PERIODS[key]}`, (v) => (typeof v === 'number' ? `${tl(v)}/kWh` : String(v).replace('-', '–'))]
  }
  if (entity === 'tarife' && key === 'price') return ['Fiyat', FIELDS.price[1]]
  return FIELDS[key] || [key]
}

function show(entity, key, value, dicts) {
  if (value === null || value === undefined || value === '') return '–'
  const [, fmt] = fieldOf(entity, key)
  if (fmt) return fmt(value, dicts)
  if (typeof value === 'boolean') return value ? 'Evet' : 'Hayır'
  if (Array.isArray(value) || typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/**
 * Değişiklik satırları: [{ label, from?, to? }]. Önce ve sonra varsa yalnızca değişen alanlar,
 * yalnız biri varsa (ekleme / silme) kaydın içeriği döner.
 */
const ORDER = Object.keys(FIELDS)
const rank = (k) => (ORDER.includes(k) ? ORDER.indexOf(k) : ORDER.length)

export function auditLines(a, baseDicts) {
  // AR-01 eşikleri nominal güce oran olarak saklanır; yüzde gösterilir
  const dicts = { ...baseDicts, pctRule: a.entity === 'alarm_kurali' && a.entity_id === 'AR-01' }
  const { entity, action, before, after } = a
  const label = (k) => {
    const [l] = fieldOf(entity, k)
    return entity === 'tarife' && PERIODS[k] && typeof (after || before)?.[k] === 'number' ? `${l} fiyatı` : l
  }
  const visible = (obj) => Object.keys(obj).filter((k) => !HIDDEN.has(k)).sort((x, y) => rank(x) - rank(y))

  // Kalıcı silmede sonra kaydı yalnızca silinen ölçüm sayısını taşır
  if (action === 'sil' && after?.silinen_olcum !== undefined) {
    return [{ label: label('silinen_olcum'), to: show(entity, 'silinen_olcum', after.silinen_olcum, dicts) }]
  }
  // Önceki hâli kaydedilmemiş durum değişikliği
  if ((action === 'etkinlestir' || action === 'pasiflestir') && !before) {
    const on = action === 'etkinlestir'
    return [{ label: 'Durum', from: on ? 'Pasif' : 'Etkin', to: on ? 'Etkin' : 'Pasif' }]
  }

  if (entity === 'tarife' && a.action === 'fiyat_sil' && before) {
    return [{ label: `${PERIODS[before.period_id] || before.period_id} fiyatı`, to: show(entity, 'price', before.price, dicts) }]
  }
  if (before && after) {
    return visible(after)
      .filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]))
      .map((k) => ({ label: label(k), from: show(entity, k, before[k], dicts), to: show(entity, k, after[k], dicts) }))
  }
  const only = after || before
  if (!only) return []
  return visible(only)
    .filter((k) => only[k] !== null && only[k] !== '')
    .map((k) => ({ label: label(k), to: show(entity, k, only[k], dicts) }))
}

function isoDay(s) {
  const [y, m, d] = s.slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

/** Kayıt sütunu: kodlar yerine adlar */
export function auditSubject(a, dicts) {
  const rec = { ...(a.before || {}), ...(a.after || {}) }
  const id = a.entity_id
  switch (a.entity) {
    case 'makine': return { main: id, sub: rec.name }
    case 'hat': return { main: rec.name || dicts.lines[id] || id, sub: rec.name ? id : null }
    case 'kullanici': return { main: rec.full_name || dicts.users[id]?.full_name || `#${id}`, sub: rec.email || dicts.users[id]?.email }
    case 'alarm_kurali': return { main: id, sub: rec.name }
    case 'senaryo': return { main: SCENARIOS[id] || id }
    case 'tarife':
      if (id === 'dilimler') return { main: 'Tarife dilimleri' }
      return { main: 'Birim fiyat', sub: `${new Date(id).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' })} itibarıyla` }
    case 'vardiya':
      if (id.startsWith('plan ')) return { main: 'Vardiya planı', sub: `${isoDay(id.slice(5))} itibarıyla` }
      if (id.startsWith('tatil ')) return { main: 'Çalışılmayan gün', sub: isoDay(id.slice(6)) }
      return { main: id }
    default: return { main: id }
  }
}
