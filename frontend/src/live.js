import { useSyncExternalStore } from 'react'

/**
 * Canlı veri deposu: tek WebSocket bağlantısı (/ws/live), en son ölçümler ve kısa geçmiş.
 * Bileşenler saniyede en fazla iki kez yeniden çizilir.
 */
const HISTORY = 600 // ~10 dk (1 sn'lik enerji mesajları)
const LATENCY_SAMPLES = 300

const state = {
  connected: false,
  energy: {},        // ref -> son enerji mesajı
  production: {},    // ref -> son üretim mesajı
  ambient: {},       // istasyon -> son ortam mesajı
  series: {},        // ref -> [{t, kw}]
  plant: [],         // [{t, kw}] tesis toplam gücü (saniyelik)
  latencies: [],     // ms: yayın zamanı -> ekrana ulaşma
  version: 0,
}

let snapshot = { ...state }
const listeners = new Set()
let dirty = false
let ws = null
let retryMs = 1000

function emit() {
  dirty = true
}

setInterval(() => {
  if (!dirty) return
  dirty = false
  state.version += 1
  snapshot = { ...state }
  listeners.forEach((l) => l())
}, 500)

// Her saniye tesis toplam gücünü örnekle (son 15 sn içinde rapor eden varlıklar)
setInterval(() => {
  const now = Date.now()
  const fresh = Object.values(state.energy).filter((m) => now - Date.parse(m.ts) < 15000)
  if (!fresh.length) return
  const kw = fresh.reduce((s, m) => s + m.guc_kw, 0)
  state.plant = [...state.plant, { t: now, kw }].slice(-HISTORY)
  emit()
}, 1000)

// Alarm olayları (açıldı / kapandı / onaylandı) ölçüm deposuna girmez; dinleyicilere iletilir
const alarmListeners = new Set()

/** Canlı alarm olaylarına abone olur; aboneliği kaldıran işlevi döndürür. */
export function onAlarmEvent(cb) {
  alarmListeners.add(cb)
  return () => alarmListeners.delete(cb)
}

function handle(msg) {
  if (msg.tip === 'alarm') {
    alarmListeners.forEach((cb) => cb(msg))
    return
  }
  const recvLatency = Date.now() - Date.parse(msg.ts)
  if (Number.isFinite(recvLatency)) {
    state.latencies.push(recvLatency)
    if (state.latencies.length > LATENCY_SAMPLES) state.latencies.shift()
  }
  if (msg.tip === 'enerji') {
    state.energy = { ...state.energy, [msg.ref]: msg }
    const prev = state.series[msg.ref] || []
    state.series = { ...state.series, [msg.ref]: [...prev, { t: Date.parse(msg.ts), kw: msg.guc_kw }].slice(-HISTORY) }
  } else if (msg.tip === 'uretim') {
    state.production = { ...state.production, [msg.ref]: msg }
  } else if (msg.tip === 'ortam') {
    state.ambient = { ...state.ambient, [msg.ref]: msg }
  }
}

let wanted = false
let retryTimer = null

function connect() {
  if (!wanted) return
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  ws = new WebSocket(`${proto}://${window.location.host}/ws/live`)
  ws.onopen = () => {
    state.connected = true
    retryMs = 1000
    emit()
    // Kopukken kaçırılmış olabilecek alarm olayları için alarm listesi yenilensin
    alarmListeners.forEach((cb) => cb({ tip: 'alarm', olay: 'yeniden_baglandi' }))
  }
  ws.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data)
      ;(Array.isArray(data) ? data : [data]).forEach(handle)
      emit()
    } catch {
      /* bozuk çerçeve yok sayılır */
    }
  }
  ws.onclose = (ev) => {
    state.connected = false
    emit()
    if (ev.code === 4401) {          // oturum süresi doldu: giriş ekranına dön
      window.dispatchEvent(new Event('oturum-bitti'))
      return
    }
    if (!wanted) return
    retryTimer = setTimeout(connect, retryMs)
    retryMs = Math.min(retryMs * 2, 15000)
  }
}

/** Oturum açılınca çağrılır (WebSocket oturum çerezini kendiliğinden gönderir). */
export function startLive() {
  if (wanted) return
  wanted = true
  connect()
}

/** Çıkışta canlı bağlantıyı kapatır ve bellekteki ölçümleri temizler. */
export function stopLive() {
  wanted = false
  clearTimeout(retryTimer)
  if (ws) ws.close()
  ws = null
  Object.assign(state, { connected: false, energy: {}, production: {}, ambient: {}, series: {}, plant: [], latencies: [] })
  emit()
}

export function useLive() {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => snapshot,
  )
}

/** %95'lik dilim gecikme (ms) — H1 hedefi: < 2000 ms */
export function p95(values) {
  if (!values.length) return null
  const sorted = [...values].sort((a, b) => a - b)
  return sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))]
}
