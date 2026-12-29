// Dedicated Axios client for CrowdShield AI FastAPI v2 (/api/v2/* on port 8000).
// Keeps Bearer token strictly out of URLs and falls back safely in non-DOM test environments.

import axios from 'axios'

const metaEnv = (import.meta as { env?: Record<string, string | undefined> }).env
export const V2_API_BASE = metaEnv?.VITE_V2_API_BASE || 'http://localhost:8000'

const V2_TOKEN_STORAGE_KEY = 'crowdshield_v2_token'

let inMemoryV2Token = ''
const unauthorizedListeners = new Set<(message: string) => void>()

function readSessionStorage(key: string): string {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return window.sessionStorage.getItem(key) || ''
    }
  } catch {
    // Ignore storage denial in restricted environments
  }
  return ''
}

function writeSessionStorage(key: string, val: string): void {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      if (val) window.sessionStorage.setItem(key, val)
      else window.sessionStorage.removeItem(key)
    }
  } catch {
    // Ignore storage denial
  }
}

export function getV2Token(): string {
  return inMemoryV2Token || readSessionStorage(V2_TOKEN_STORAGE_KEY)
}

export function setV2Token(token: string): void {
  inMemoryV2Token = (token || '').trim()
  writeSessionStorage(V2_TOKEN_STORAGE_KEY, inMemoryV2Token)
}

export function clearV2Token(): void {
  inMemoryV2Token = ''
  writeSessionStorage(V2_TOKEN_STORAGE_KEY, '')
}

if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('cs:v2-logout', () => {
    clearV2Token()
  })
}

export function onV2Unauthorized(listener: (message: string) => void): () => void {
  unauthorizedListeners.add(listener)
  return () => {
    unauthorizedListeners.delete(listener)
  }
}

export function notifyV2Unauthorized(message = 'Session expired. Please sign in again.'): void {
  clearV2Token()
  unauthorizedListeners.forEach((listener) => listener(message))
}

const v2Api = axios.create({
  baseURL: V2_API_BASE,
  headers: { 'Content-Type': 'application/json' },
})

v2Api.interceptors.request.use((config) => {
  const token = getV2Token()
  if (token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

v2Api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const url = String(error?.config?.url || '')
    if (status === 401 && !url.includes('/auth/login')) {
      const msg =
        error?.response?.data?.error ||
        error?.response?.data?.message ||
        'Your FastAPI v2 session expired. Please sign in again.'
      notifyV2Unauthorized(msg)
    }
    return Promise.reject(error)
  },
)

export default v2Api
