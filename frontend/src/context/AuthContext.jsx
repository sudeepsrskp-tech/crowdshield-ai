// context/AuthContext.jsx - Holds the logged-in user (via Flask session
// cookie) and keeps auth state synchronized on logout, expiry, and across tabs.

import { createContext, useContext, useEffect, useState, useCallback } from 'react'
import api, { onFlaskUnauthorized } from '../api'

const AuthContext = createContext(null)
const V2_TOKEN_STORAGE_KEY = 'crowdshield_v2_token'
const LOGOUT_SYNC_KEY = 'crowdshield_logout_at'

function clearAllClientAuth(broadcastCrossTab = true) {
  try {
    if (typeof window !== 'undefined') {
      window.sessionStorage?.removeItem?.(V2_TOKEN_STORAGE_KEY)
      if (typeof window.dispatchEvent === 'function' && typeof CustomEvent === 'function') {
        window.dispatchEvent(new CustomEvent('cs:v2-logout'))
      }
      if (broadcastCrossTab) {
        window.localStorage?.setItem?.(LOGOUT_SYNC_KEY, String(Date.now()))
      }
    }
  } catch {
    // Ignore storage denial in restricted contexts or tests
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  const refreshUser = useCallback(async () => {
    try {
      const { data } = await api.get('/api/auth/me')
      setUser(data.user)
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refreshUser()
  }, [refreshUser])

  useEffect(() => {
    const unsub = onFlaskUnauthorized(() => {
      clearAllClientAuth(false)
      setUser(null)
    })
    const onStorage = (event) => {
      if (event?.key === LOGOUT_SYNC_KEY) {
        clearAllClientAuth(false)
        setUser(null)
      }
    }
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
      window.addEventListener('storage', onStorage)
    }
    return () => {
      unsub()
      if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
        window.removeEventListener('storage', onStorage)
      }
    }
  }, [])

  const logout = async () => {
    try {
      await api.post('/api/auth/logout')
    } finally {
      clearAllClientAuth(true)
      setUser(null)
    }
  }

  return (
    <AuthContext.Provider value={{ user, setUser, loading, refreshUser, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  return useContext(AuthContext)
}
