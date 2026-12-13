import { useEffect, useState, useCallback } from 'react'

/** API hatası: sunucunun Türkçe açıklamasını taşır. */
export class ApiError extends Error {
  constructor(status, message) {
    super(message)
    this.status = status
  }
}

function describe(detail) {
  if (!detail) return null
  if (typeof detail === 'string') return detail
  // FastAPI doğrulama hataları: [{loc: [...], msg: '...'}]
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc?.slice(1).join('.') || ''}: ${d.msg}`.replace(/^: /, '')).join(' · ')
  }
  return JSON.stringify(detail)
}

// Kullanıcının beklediği istekler (sayfanın ilk yüklemesi, kaydetme) üst çubuktaki ilerleme çizgisini gösterir.
// Arka plandaki periyodik yenilemeler sayılmaz; yoksa çizgi birkaç saniyede bir yanıp söner.
let pending = 0
const listeners = new Set()
function track(delta) {
  pending = Math.max(0, pending + delta)
  listeners.forEach((f) => f(pending))
}
export function onPending(f) {
  listeners.add(f)
  return () => listeners.delete(f)
}

export async function request(method, path, body, { background = false } = {}) {
  const visible = !background
  if (visible) track(1)
  try {
    return await send(method, path, body)
  } finally {
    if (visible) track(-1)
  }
}

async function send(method, path, body) {
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (res.status === 401 && !path.endsWith('/auth/login')) {
    window.dispatchEvent(new Event('oturum-bitti'))
  }
  const data = res.headers.get('content-type')?.includes('json') ? await res.json() : null
  if (!res.ok) throw new ApiError(res.status, describe(data?.detail) || `${res.status} ${res.statusText}`)
  return data
}

export const getJson = (path) => request('GET', path)
export const postJson = (path, body = {}) => request('POST', path, body)
export const putJson = (path, body) => request('PUT', path, body)
export const delJson = (path) => request('DELETE', path)

/** Bir REST ucunu yükler ve isteğe bağlı olarak `intervalMs` aralıkla yeniler. */
export function useApi(path, intervalMs = 0) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(async (background = false) => {
    if (!path) return
    try {
      setData(await request('GET', path, undefined, { background }))
      setError(null)
    } catch (e) {
      setError(e.message)
    }
  }, [path])

  useEffect(() => {
    load()
    if (!intervalMs) return undefined
    const id = setInterval(() => load(true), intervalMs)
    return () => clearInterval(id)
  }, [load, intervalMs])

  return { data, error, reload: load }
}
