import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { getJson, postJson } from './api.js'
import { startLive, stopLive } from './live.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(undefined) // undefined: kontrol ediliyor, null: giriş yok

  useEffect(() => {
    let timer
    // Yalnızca 401 "oturum yok" demektir; API yeniden başlarken (502/ağ hatası) giriş ekranına atılmaz
    const check = () => getJson('/api/v1/auth/me').then(setUser).catch((e) => {
      if (e.status === 401) setUser(null)
      else timer = setTimeout(check, 2000)
    })
    check()
    const expired = () => setUser(null)
    window.addEventListener('oturum-bitti', expired)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('oturum-bitti', expired)
    }
  }, [])

  // Canlı veri bağlantısı yalnızca oturum açıkken
  useEffect(() => {
    if (user) startLive()
    else stopLive()
  }, [user])

  const login = useCallback(async (email, password) => {
    const res = await postJson('/api/v1/auth/login', { email, password })
    setUser(res.user)
  }, [])

  const logout = useCallback(async () => {
    try {
      await postJson('/api/v1/auth/logout')
    } finally {
      setUser(null)
    }
  }, [])

  const can = useCallback((permission) => Boolean(user?.permissions?.includes(permission)), [user])

  return <AuthContext.Provider value={{ user, login, logout, can }}>{children}</AuthContext.Provider>
}

export function useAuth() {
  return useContext(AuthContext)
}
